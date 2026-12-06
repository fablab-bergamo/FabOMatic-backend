"""Firmware update of the boards over the network (OTA).

The Fab-O-Matic firmware runs the ArduinoOTA service of the ESP32 Arduino core: this module is the
host side of that protocol (what the `espota.py` tool of the core does), so that the backend can push
a firmware image to the boards it knows.

Protocol, as implemented by ArduinoOTA.cpp:

1. The host listens on a TCP port and sends a UDP invitation "<command> <tcp port> <size> <md5>" to the
   board (port 3232).
2. The board answers "OK", or "AUTH <nonce>" when it has a password. The host then sends
   "200 <cnonce> <response>" and the board answers "OK" or an error text.
3. The board connects back to the TCP port of the host. The host sends the image in chunks, the board
   acknowledges each write with the number of bytes written and ends with "OK".

The firmware reboots on the new image by itself, when the machine is idle. The upload only tells that
the board accepted the image: BoardRegistry.update_outcome tells if the board came back afterwards.
"""

import hashlib
import logging
import secrets
import socket
import struct
import threading
from dataclasses import dataclass
from time import monotonic, time
from typing import Callable

OTA_DEFAULT_PORT = 3232

CMD_FLASH = 0
CMD_AUTH = 200

ESP_IMAGE_MAGIC = 0xE9
MAX_IMAGE_SIZE = 16 * 1024 * 1024
CHUNK_SIZE = 1024

# chip_id field of the image header (esp_chip_id_t)
CHIP_NAMES = {
    0x0000: "ESP32",
    0x0002: "ESP32-S2",
    0x0005: "ESP32-C3",
    0x0009: "ESP32-S3",
    0x000C: "ESP32-C2",
    0x000D: "ESP32-C6",
    0x0010: "ESP32-H2",
}

INVITATION_TRIES = 4
INVITATION_TIMEOUT_S = 5
AUTH_TIMEOUT_S = 10
CONNECT_TIMEOUT_S = 20
CHUNK_TIMEOUT_S = 30
RESULT_TIMEOUT_S = 60


class OTAError(Exception):
    """The image could not be loaded on the board. The message can be shown to the user."""


class FirmwareImage:
    """A firmware image (the `firmware.bin` of a PlatformIO build)."""

    def __init__(self, data: bytes, filename: str = "firmware.bin"):
        if len(data) < 24 or data[0] != ESP_IMAGE_MAGIC:
            raise ValueError("Not an ESP32 application image")
        if len(data) > MAX_IMAGE_SIZE:
            raise ValueError("Image is too large")
        self.data = data
        self.filename = filename
        self.md5 = hashlib.md5(data).hexdigest()  # nosec: integrity check required by the protocol
        self.chip_id = struct.unpack_from("<H", data, 12)[0]

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def chip_name(self) -> str:
        return CHIP_NAMES.get(self.chip_id, f"chip 0x{self.chip_id:04x}")

    def is_built_for(self, build: str) -> bool:
        """Tell if the image is the given firmware build (PlatformIO environment, e.g. hardware-rev0-it_IT).

        The firmware announces its build name in the alive message, so the name is a string of the image.
        """
        if not build:
            return False
        return b"\x00" + build.encode() + b"\x00" in self.data


def board_build(fw_version: str) -> str:
    """Extract the build name from the version announced by a board ("<build>,<git version>").

    Returns an empty string for firmwares which do not announce their build.
    """
    if fw_version and "," in fw_version:
        return fw_version.split(",", 1)[0].strip()
    return ""


def _auth_reply(nonce: str, password: str) -> str:
    """Answer to the authentication challenge of the board."""
    if len(nonce) == 32:
        # Boards built with an ESP32 Arduino core older than 3.3.1
        cnonce = secrets.token_hex(16)
        password_hash = hashlib.md5(password.encode()).hexdigest()  # nosec
        response = hashlib.md5(f"{password_hash}:{nonce}:{cnonce}".encode()).hexdigest()  # nosec
    elif len(nonce) == 64:
        cnonce = secrets.token_hex(32)
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        key = hashlib.pbkdf2_hmac("sha256", password_hash.encode(), f"{nonce}:{cnonce}".encode(), 10000).hex()
        response = hashlib.sha256(f"{key}:{nonce}:{cnonce}".encode()).hexdigest()
    else:
        raise OTAError("Unexpected authentication challenge from the board")
    return f"{CMD_AUTH} {cnonce} {response}\n"


def _invite(udp: socket.socket, tcp_port: int, password: str, image: FirmwareImage) -> None:
    """Announce the image to the board and authenticate."""
    invitation = f"{CMD_FLASH} {tcp_port} {image.size} {image.md5}\n".encode()
    answer = None
    udp.settimeout(INVITATION_TIMEOUT_S)
    for _ in range(INVITATION_TRIES):
        try:
            udp.send(invitation)
            answer = udp.recv(128).decode(errors="replace")
            break
        except OSError:
            # No answer (timeout), or port closed (connection refused on a connected UDP socket)
            continue
    if answer is None:
        raise OTAError("No answer from the board")

    if answer == "OK":
        return
    if not answer.startswith("AUTH "):
        raise OTAError(f"Unexpected answer from the board: {answer}")
    if not password:
        # Leave the board in its idle state: it is now waiting for an authentication message
        udp.send(f"{CMD_AUTH} 0 0\n".encode())
        raise OTAError("The board requires the OTA password")

    udp.send(_auth_reply(answer.split()[1], password).encode())
    udp.settimeout(AUTH_TIMEOUT_S)
    try:
        answer = udp.recv(128).decode(errors="replace")
    except OSError as e:
        raise OTAError("No answer to the authentication") from e
    if answer != "OK":
        raise OTAError("Wrong OTA password" if "Authentication Failed" in answer else answer)


def _accept_board(server: socket.socket, board_ip: str) -> socket.socket:
    """Wait for the connection of the board. The image holds secrets: nobody else gets it."""
    deadline = monotonic() + CONNECT_TIMEOUT_S
    while True:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise OTAError("The board did not connect back to the backend (firewall?)")
        server.settimeout(remaining)
        try:
            connection, address = server.accept()
        except OSError as e:
            raise OTAError("The board did not connect back to the backend (firewall?)") from e
        if address[0] == board_ip:
            return connection
        logging.warning("OTA: refused connection from %s while waiting for board %s", address[0], board_ip)
        connection.close()


def _send_image(connection: socket.socket, image: FirmwareImage, progress: Callable[[int, int], None] | None) -> None:
    """Send the image and wait for the verdict of the board."""
    received = b""
    try:
        connection.settimeout(CHUNK_TIMEOUT_S)
        for offset in range(0, image.size, CHUNK_SIZE):
            connection.sendall(image.data[offset : offset + CHUNK_SIZE])
            # The board acknowledges each write with the number of bytes written
            ack = connection.recv(32)
            if not ack:
                raise OTAError("The board closed the connection during the upload")
            received = (received + ack)[-64:]
            if progress:
                progress(min(offset + CHUNK_SIZE, image.size), image.size)

        # After the last write the board checks the image and answers OK, or an error text
        deadline = monotonic() + RESULT_TIMEOUT_S
        while b"OK" not in received:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise OTAError("No confirmation from the board after the upload")
            connection.settimeout(remaining)
            data = connection.recv(64)
            if not data:
                reason = received.decode(errors="replace").lstrip("0123456789").strip()
                raise OTAError(f"The board rejected the image: {reason}" if reason else "The board rejected the image")
            received = (received + data)[-128:]
    except OSError as e:
        raise OTAError(f"Connection with the board lost: {e}") from e


def upload_firmware(
    host: str,
    image: FirmwareImage,
    password: str = "",
    port: int = OTA_DEFAULT_PORT,
    progress: Callable[[int, int], None] | None = None,
) -> None:
    """Load a firmware image on a board. Blocks until the board has accepted the image (1-2 minutes).

    Args:
        host: IP address of the board
        image: the firmware image
        password: OTA password compiled in the firmware running on the board
        port: UDP port of the ArduinoOTA service of the board
        progress: called with (bytes sent, total bytes) during the upload

    Raises:
        OTAError: the image was not loaded
    """
    try:
        family, _, _, _, remote = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
    except OSError as e:
        raise OTAError(f"Invalid board address {host}") from e

    with socket.socket(family, socket.SOCK_STREAM) as server, socket.socket(family, socket.SOCK_DGRAM) as udp:
        try:
            # A connected UDP socket only receives the answers of the board, and tells which local address
            # reaches it: this is the address the board connects back to.
            udp.connect(remote)
            server.bind((udp.getsockname()[0], 0))
            server.listen(1)
        except OSError as e:
            raise OTAError(f"Cannot reach the board: {e}") from e

        _invite(udp, server.getsockname()[1], password, image)
        connection = _accept_board(server, remote[0])
        with connection:
            _send_image(connection, image, progress)


@dataclass
class OTATarget:
    """A board to update."""

    board_id: int
    machine_id: int
    machine_name: str
    ip_address: str
    serial: str = ""


class OTAJob:
    """State of the update of one board."""

    QUEUED = "queued"
    UPLOADING = "uploading"
    SUCCESS = "success"
    FAILED = "failed"

    def __init__(self, target: OTATarget):
        self.target = target
        self.state = OTAJob.QUEUED
        self.progress = 0
        self.message = ""
        self.finished_at = None

    def serialize(self) -> dict:
        return {
            "board_id": self.target.board_id,
            "machine_id": self.target.machine_id,
            "machine_name": self.target.machine_name,
            "ip_address": self.target.ip_address,
            "serial": self.target.serial,
            "state": self.state,
            "progress": self.progress,
            "message": self.message,
            "finished_at": self.finished_at,
        }


class OTAManager:
    """Updates boards in a background thread, one board at a time, and keeps the outcome of the last run."""

    def __init__(self, uploader=None):
        self._uploader = uploader
        self._lock = threading.Lock()
        self._jobs: list[OTAJob] = []
        self._thread = None
        self._filename = ""

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, image: FirmwareImage, targets: list[OTATarget], password: str, port: int = OTA_DEFAULT_PORT):
        """Start updating the boards.

        Raises:
            RuntimeError: an update is already running
        """
        with self._lock:
            if self.busy:
                raise RuntimeError("A firmware update is already running")
            self._jobs = [OTAJob(target) for target in targets]
            self._filename = image.filename
            self._thread = threading.Thread(
                target=self._run, args=(list(self._jobs), image, password, port), name="board-ota", daemon=True
            )
            self._thread.start()

    def _run(self, jobs: list[OTAJob], image: FirmwareImage, password: str, port: int):
        uploader = self._uploader or upload_firmware
        for job in jobs:
            target = job.target
            job.state = OTAJob.UPLOADING
            logging.info(
                "OTA: loading %s (%d bytes) on board %s of machine %d",
                image.filename,
                image.size,
                target.ip_address,
                target.machine_id,
            )

            def progress(sent: int, total: int, job=job):
                job.progress = int(sent * 100 / total) if total else 100

            try:
                uploader(target.ip_address, image, password, port, progress)
                job.progress = 100
                job.state = OTAJob.SUCCESS
                logging.info("OTA: board %s of machine %d accepted the image", target.ip_address, target.machine_id)
            except OTAError as e:
                job.message = str(e)
                job.state = OTAJob.FAILED
                logging.error("OTA: board %s of machine %d failed: %s", target.ip_address, target.machine_id, e)
            except Exception as e:  # pylint: disable=broad-except
                job.message = str(e)
                job.state = OTAJob.FAILED
                logging.error("OTA: board %s failed: %s", target.ip_address, e, exc_info=True)
            job.finished_at = time()

    def status(self) -> dict:
        """State of the running update, or of the last one."""
        return {
            "busy": self.busy,
            "filename": self._filename,
            "jobs": [job.serialize() for job in self._jobs],
        }

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the end of the running update."""
        if self._thread is not None:
            self._thread.join(timeout)


ota_manager = OTAManager()
