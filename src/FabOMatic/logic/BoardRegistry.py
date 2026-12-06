"""Boards seen on the network, by serial number.

A board tells which machine it drives: the machine ID is saved in its flash, not in the backend. This
module remembers what every board last announced (alive message), so that the backend can:

- list the boards which have no machine yet (they announce themselves as machine 0) or which announce
  a machine the backend does not know, and give them one (see MsgMapper.assignBoard);
- tell when two boards claim the same machine;
- check that a board comes back as the same machine after a firmware update.

The registry is kept in memory: boards announce themselves every two minutes, so it is complete again
a few minutes after a restart of the backend.
"""

import threading
from dataclasses import dataclass
from time import time

# Machine ID announced by a board which has not been given a machine (firmware default)
UNASSIGNED_MACHINE_ID = 0

# A board is online if it announced itself within this delay. It must be longer than the period of the
# alive message (MQTT_ALIVE_PERIOD, 2 minutes in the firmware): this is the only message which feeds the
# registry, and the only one sent by a board without machine. With a shorter delay a board which works
# is offline part of the time, and cannot be given a machine then.
ONLINE_S = 150
# Boards not seen for this long are forgotten
FORGET_S = 24 * 3600

# After a firmware upload the board restarts within seconds: an announce later than this delay after the
# upload comes from the new firmware
REBOOT_MARGIN_S = 20
# A board which did not announce itself this long after the upload is reported as missing
BACK_TIMEOUT_S = 300


@dataclass
class SeenBoard:
    """What a board last announced."""

    serial: str
    machine_id: int
    ip_address: str
    fw_version: str
    heap: int
    last_seen: float
    known_machine: bool

    def is_online(self, now: float | None = None) -> bool:
        return (time() if now is None else now) - self.last_seen < ONLINE_S

    @property
    def unassigned(self) -> bool:
        """True if the board has no machine, or a machine the backend does not know."""
        return self.machine_id == UNASSIGNED_MACHINE_ID or not self.known_machine


class BoardRegistry:
    """Last announce of every board, by serial number. Thread-safe: fed by the MQTT thread, read by the web."""

    def __init__(self):
        self._lock = threading.Lock()
        self._boards: dict[str, SeenBoard] = {}

    def seen(
        self,
        machine_id: int,
        serial: str,
        ip_address: str,
        fw_version: str,
        heap: int = 0,
        known_machine: bool = True,
        now: float | None = None,
    ) -> None:
        """Record the announce of a board. Firmwares older than 0.6.7 have no serial number: ignored."""
        if not serial or serial == "?":
            return
        now = time() if now is None else now
        with self._lock:
            self._boards[serial] = SeenBoard(serial, machine_id, ip_address, fw_version, heap, now, known_machine)
            for old in [key for key, board in self._boards.items() if now - board.last_seen > FORGET_S]:
                del self._boards[old]

    def get(self, serial: str) -> SeenBoard | None:
        with self._lock:
            return self._boards.get(serial)

    def online(self, now: float | None = None) -> list[SeenBoard]:
        """Boards which announced themselves recently, by serial number."""
        with self._lock:
            boards = list(self._boards.values())
        return sorted((board for board in boards if board.is_online(now)), key=lambda board: board.serial)

    def unassigned(self, now: float | None = None) -> list[SeenBoard]:
        """Online boards without a machine: they keep their machine locked until they are given one."""
        return [board for board in self.online(now) if board.unassigned]

    def online_for(self, machine_id: int, now: float | None = None) -> list[SeenBoard]:
        """Online boards announcing themselves as the given machine."""
        return [board for board in self.online(now) if board.machine_id == machine_id and not board.unassigned]

    def duplicates(self, now: float | None = None) -> dict[int, list[SeenBoard]]:
        """Machines claimed by several online boards. One of them was given the wrong machine."""
        claims: dict[int, list[SeenBoard]] = {}
        for board in self.online(now):
            if not board.unassigned:
                claims.setdefault(board.machine_id, []).append(board)
        return {machine_id: boards for machine_id, boards in claims.items() if len(boards) > 1}

    def clear(self) -> None:
        with self._lock:
            self._boards.clear()


# Outcome of a firmware update, once the board has accepted the image
RESTARTING = "restarting"  # not seen yet with the new firmware
BACK = "back"  # announced itself again, as the same machine
MOVED = "moved"  # announced itself again, as another machine or without machine
MISSING = "missing"  # did not announce itself again


def update_outcome(board: SeenBoard | None, machine_id: int, finished_at: float, now: float | None = None) -> str:
    """Tell if a board came back after a firmware update.

    Args:
        board: last announce of the board, None if it was never seen
        machine_id: machine the board was driving before the update
        finished_at: time when the board accepted the image
    """
    now = time() if now is None else now
    if board is not None and board.last_seen > finished_at + REBOOT_MARGIN_S:
        return BACK if board.machine_id == machine_id and not board.unassigned else MOVED
    return MISSING if now - finished_at > BACK_TIMEOUT_S else RESTARTING


board_registry = BoardRegistry()
