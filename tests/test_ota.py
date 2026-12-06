"""Test the firmware update of the boards (OTA) against a simulated board."""

# pylint: disable=missing-function-docstring,missing-class-docstring

import hashlib
import socket
import threading
import unittest
from unittest.mock import patch

from FabOMatic.logic import BoardOTA
from FabOMatic.logic.BoardOTA import FirmwareImage, OTAError, OTAJob, OTAManager, OTATarget, board_build


def make_image(build: str = "hardware-rev0-it_IT", size: int = 5000, chip_id: int = 9) -> bytes:
    """A fake ESP32 application image: valid header, the build name as a string, padding."""
    header = bytearray(24)
    header[0] = 0xE9
    header[12:14] = chip_id.to_bytes(2, "little")
    body = b'"version":"\x00' + build.encode() + b"\x00"
    padding = bytes(i % 251 for i in range(size - len(header) - len(body)))
    return bytes(header) + body + padding


class FakeBoard(threading.Thread):
    """Board side of the OTA protocol, written after ArduinoOTA.cpp of the ESP32 Arduino core.

    legacy=True behaves like the cores older than 3.3.1 (MD5 challenge).
    """

    def __init__(self, password: str = "", legacy: bool = False, corrupt: bool = False):
        super().__init__(daemon=True)
        self.password = password
        self.legacy = legacy
        self.corrupt = corrupt
        self.received = None
        self.error = None
        self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp.bind(("127.0.0.1", 0))
        self._udp.settimeout(0.1)
        self.port = self._udp.getsockname()[1]
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()
        self.join(5)
        self._udp.close()

    def _hash(self, text: str) -> str:
        return (hashlib.md5 if self.legacy else hashlib.sha256)(text.encode()).hexdigest()

    def _expected_response(self, nonce: str, cnonce: str) -> str:
        stored = self._hash(self.password)
        if self.legacy:
            return self._hash(f"{stored}:{nonce}:{cnonce}")
        key = hashlib.pbkdf2_hmac("sha256", stored.encode(), f"{nonce}:{cnonce}".encode(), 10000).hex()
        return self._hash(f"{key}:{nonce}:{cnonce}")

    def run(self):
        try:
            self._serve()
        except Exception as e:  # pylint: disable=broad-except
            self.error = e

    def _serve(self):
        waiting_auth = False
        nonce = ""
        update = None
        hash_length = 32 if self.legacy else 64
        while not self._stop_event.is_set():
            try:
                data, sender = self._udp.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                continue
            fields = data.decode().split()
            if not waiting_auth:
                if len(fields) != 4 or fields[0] != "0" or len(fields[3]) != 32:
                    continue
                update = (int(fields[1]), int(fields[2]), fields[3])
                if self.password:
                    nonce = self._hash(f"nonce{len(data)}{sender[1]}")
                    self._udp.sendto(f"AUTH {nonce}".encode(), sender)
                    waiting_auth = True
                    continue
            else:
                waiting_auth = False
                if fields[0] != "200" or len(fields) != 3:
                    continue
                if len(fields[1]) != hash_length or len(fields[2]) != hash_length:
                    continue
                if fields[2] != self._expected_response(nonce, fields[1]):
                    self._udp.sendto(b"Authentication Failed", sender)
                    continue
            self._udp.sendto(b"OK", sender)
            self._run_update(sender[0], *update)

    def _run_update(self, host: str, tcp_port: int, size: int, md5: str):
        received = b""
        with socket.create_connection((host, tcp_port), timeout=5) as client:
            while len(received) < size:
                data = client.recv(1460)
                if not data:
                    return
                received += data
                client.sendall(str(len(data)).encode())
            if self.corrupt or hashlib.md5(received).hexdigest() != md5:
                client.sendall(b"MD5 Check Failed")
                return
            client.sendall(b"OK")
        self.received = received


class TestFirmwareImage(unittest.TestCase):
    def test_rejects_other_files(self):
        for data in [b"", b"\xe9", b"PK\x03\x04" + bytes(100), b"SQLite format 3\x00" + bytes(100)]:
            with self.assertRaises(ValueError):
                FirmwareImage(data)

    def test_rejects_oversized_image(self):
        with patch.object(BoardOTA, "MAX_IMAGE_SIZE", 1000):
            with self.assertRaises(ValueError):
                FirmwareImage(make_image())

    def test_header(self):
        image = FirmwareImage(make_image(chip_id=9), "fw.bin")
        self.assertEqual(image.size, 5000)
        self.assertEqual(image.chip_name, "ESP32-S3")
        self.assertEqual(image.md5, hashlib.md5(image.data).hexdigest())
        self.assertEqual(FirmwareImage(make_image(chip_id=0)).chip_name, "ESP32")
        self.assertIn("0x0077", FirmwareImage(make_image(chip_id=0x77)).chip_name)

    def test_build_detection(self):
        image = FirmwareImage(make_image("hardware-rev0-it_IT"))
        self.assertTrue(image.is_built_for("hardware-rev0-it_IT"))
        self.assertFalse(image.is_built_for("hardware-rev0-en_US"))
        self.assertFalse(image.is_built_for("hardware-rev0"), "A prefix of the build name is another build")
        self.assertFalse(image.is_built_for(""))

    def test_board_build(self):
        self.assertEqual(board_build("hardware-rev0-it_IT,1.0.2-30-g99bce4e"), "hardware-rev0-it_IT")
        self.assertEqual(board_build("0.6.7"), "", "Old firmwares do not announce their build")
        self.assertEqual(board_build(""), "")
        self.assertEqual(board_build(None), "")


class TestUpload(unittest.TestCase):
    def setUp(self):
        self.image = FirmwareImage(make_image(), "firmware.bin")
        self.boards = []

    def tearDown(self):
        for board in self.boards:
            board.stop()

    def board(self, **kwargs) -> FakeBoard:
        board = FakeBoard(**kwargs)
        board.start()
        self.boards.append(board)
        return board

    def upload(self, board: FakeBoard, password: str = "", progress=None):
        BoardOTA.upload_firmware("127.0.0.1", self.image, password, board.port, progress)
        board.stop()
        self.assertIsNone(board.error)

    def test_upload_without_password(self):
        board = self.board()
        steps = []
        self.upload(board, progress=lambda sent, total: steps.append((sent, total)))
        self.assertEqual(board.received, self.image.data)
        self.assertEqual(steps[-1], (5000, 5000))
        self.assertEqual(steps, sorted(steps))

    def test_upload_with_password(self):
        board = self.board(password="s3cret")
        self.upload(board, "s3cret")
        self.assertEqual(board.received, self.image.data)

    def test_upload_to_old_arduino_core(self):
        board = self.board(password="s3cret", legacy=True)
        self.upload(board, "s3cret")
        self.assertEqual(board.received, self.image.data)

    def test_wrong_password(self):
        for legacy in (False, True):
            board = self.board(password="s3cret", legacy=legacy)
            with self.assertRaisesRegex(OTAError, "Wrong OTA password"):
                BoardOTA.upload_firmware("127.0.0.1", self.image, "guess", board.port)
            self.assertIsNone(board.received)

    def test_missing_password_leaves_the_board_ready(self):
        board = self.board(password="s3cret")
        with self.assertRaisesRegex(OTAError, "requires the OTA password"):
            BoardOTA.upload_firmware("127.0.0.1", self.image, "", board.port)
        # The board must not be left waiting for an authentication: the next attempt works at once
        self.upload(board, "s3cret")
        self.assertEqual(board.received, self.image.data)

    def test_image_rejected_by_the_board(self):
        board = self.board(corrupt=True)
        with self.assertRaisesRegex(OTAError, "rejected the image: MD5 Check Failed"):
            BoardOTA.upload_firmware("127.0.0.1", self.image, "", board.port)

    def test_no_board(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        with patch.object(BoardOTA, "INVITATION_TIMEOUT_S", 0.1):
            with self.assertRaisesRegex(OTAError, "No answer from the board"):
                BoardOTA.upload_firmware("127.0.0.1", self.image, "", port)

    def test_board_does_not_connect_back(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as mute:
            mute.bind(("127.0.0.1", 0))
            answered = threading.Event()

            def answer_ok():
                _data, sender = mute.recvfrom(256)
                mute.sendto(b"OK", sender)
                answered.set()

            threading.Thread(target=answer_ok, daemon=True).start()
            with patch.object(BoardOTA, "CONNECT_TIMEOUT_S", 0.3):
                with self.assertRaisesRegex(OTAError, "did not connect back"):
                    BoardOTA.upload_firmware("127.0.0.1", self.image, "", mute.getsockname()[1])
            self.assertTrue(answered.is_set())

    def test_invalid_address(self):
        with self.assertRaises(OTAError):
            BoardOTA.upload_firmware("not an address", self.image)


class TestManager(unittest.TestCase):
    def setUp(self):
        self.image = FirmwareImage(make_image(), "firmware.bin")
        self.targets = [OTATarget(1, 1, "LASER 1", "10.0.0.1"), OTATarget(2, 2, "PRINTER 1", "10.0.0.2")]

    def test_boards_are_updated_one_after_the_other(self):
        calls = []

        def uploader(host, image, password, port, progress):
            calls.append((host, image.filename, password, port))
            progress(image.size // 2, image.size)
            if host == "10.0.0.1":
                raise OTAError("Wrong OTA password")

        manager = OTAManager(uploader)
        manager.start(self.image, self.targets, "pw", 3232)
        manager.wait(5)

        self.assertEqual(calls, [("10.0.0.1", "firmware.bin", "pw", 3232), ("10.0.0.2", "firmware.bin", "pw", 3232)])
        status = manager.status()
        self.assertFalse(status["busy"])
        self.assertEqual(status["filename"], "firmware.bin")
        first, second = status["jobs"]
        self.assertEqual((first["state"], first["message"]), (OTAJob.FAILED, "Wrong OTA password"))
        self.assertEqual((second["state"], second["progress"]), (OTAJob.SUCCESS, 100))
        self.assertNotIn("pw", str(status), "The password must not leak in the status")

    def test_unexpected_error_does_not_stop_the_run(self):
        def uploader(host, *_args):
            if host == "10.0.0.1":
                raise KeyError("bug")

        manager = OTAManager(uploader)
        manager.start(self.image, self.targets, "", 3232)
        manager.wait(5)
        self.assertEqual([job["state"] for job in manager.status()["jobs"]], [OTAJob.FAILED, OTAJob.SUCCESS])

    def test_only_one_run_at_a_time(self):
        release = threading.Event()
        manager = OTAManager(lambda *_args: release.wait(5))
        manager.start(self.image, self.targets[:1], "", 3232)
        try:
            self.assertTrue(manager.status()["busy"])
            self.assertEqual(manager.status()["jobs"][0]["state"], OTAJob.UPLOADING)
            with self.assertRaises(RuntimeError):
                manager.start(self.image, self.targets, "", 3232)
            self.assertEqual(len(manager.status()["jobs"]), 1, "The refused run must not replace the running one")
        finally:
            release.set()
            manager.wait(5)
        manager.start(self.image, self.targets, "", 3232)
        manager.wait(5)
        self.assertEqual(len(manager.status()["jobs"]), 2)


if __name__ == "__main__":
    unittest.main()
