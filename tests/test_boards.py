"""Test the configuration of the boards: boards without machine, assignment, check after a firmware update."""

# pylint: disable=missing-function-docstring,missing-class-docstring

import io
import json
import unittest
from time import time
from types import SimpleNamespace
from unittest.mock import patch

from tests.common import get_simple_db  # must come first: switches to the test settings
from FabOMatic.database.models import Board, Machine, Use
from FabOMatic.logic import BoardRegistry
from FabOMatic.logic.BoardOTA import OTAManager
from FabOMatic.logic.BoardRegistry import BoardRegistry as Registry
from FabOMatic.logic.BoardRegistry import SeenBoard, update_outcome
from FabOMatic.logic.MsgMapper import MsgMapper
from FabOMatic.mqtt.mqtt_types import AliveQuery, AssignRequest, MachineQuery
from FabOMatic.web.webapplication import app
from tests.test_web import ADMIN, STAFF, WebTestCase

BUILD = "hardware-rev0-it_IT"


class FakeMQTT:
    """Records what the backend publishes."""

    def __init__(self, connected=True):
        self.connected = connected
        self.requests = []
        self.replies = []

    def publishRequest(self, machine, message):
        if self.connected:
            self.requests.append((machine, json.loads(message)))
        return self.connected

    def publishReply(self, machine, message):
        self.replies.append((machine, json.loads(message)))
        return True

    def setMessageCallback(self, callback):
        pass


class TestBoardRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = Registry()
        self.now = time()

    def test_board_without_machine(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", BUILD + ",1.1", 1000, known_machine=False, now=self.now)
        self.registry.seen(3, "112233445566", "10.0.0.3", BUILD + ",1.1", 1000, now=self.now)
        self.assertEqual([board.serial for board in self.registry.unassigned(self.now)], ["aabbccddeeff"])
        self.assertEqual([board.serial for board in self.registry.online_for(3, self.now)], ["112233445566"])
        self.assertEqual(self.registry.duplicates(self.now), {})

    def test_board_of_an_unknown_machine(self):
        self.registry.seen(77, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False, now=self.now)
        self.assertEqual([board.machine_id for board in self.registry.unassigned(self.now)], [77])
        self.assertEqual(self.registry.online_for(77, self.now), [])

    def test_assigned_board_leaves_the_list(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False, now=self.now)
        self.registry.seen(3, "aabbccddeeff", "10.0.0.9", "1.1", now=self.now + 10)
        self.assertEqual(self.registry.unassigned(self.now + 10), [])
        self.assertEqual(self.registry.get("aabbccddeeff").machine_id, 3)

    def test_offline_boards_are_not_listed(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False, now=self.now)
        later = self.now + BoardRegistry.ONLINE_S + 1
        self.assertEqual(self.registry.unassigned(later), [])
        self.assertFalse(self.registry.get("aabbccddeeff").is_online(later))

    def test_old_boards_are_forgotten(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False, now=self.now)
        self.registry.seen(1, "112233445566", "10.0.0.1", "1.1", now=self.now + BoardRegistry.FORGET_S + 1)
        self.assertIsNone(self.registry.get("aabbccddeeff"))

    def test_boards_without_serial_are_ignored(self):
        for serial in ["", "?", None]:
            self.registry.seen(0, serial, "10.0.0.9", "0.6.0", known_machine=False, now=self.now)
        self.assertEqual(self.registry.online(self.now), [])

    def test_two_boards_claiming_one_machine(self):
        self.registry.seen(3, "aabbccddeeff", "10.0.0.9", "1.1", now=self.now)
        self.registry.seen(3, "112233445566", "10.0.0.3", "1.1", now=self.now)
        self.registry.seen(4, "ffffffffffff", "10.0.0.4", "1.1", now=self.now)
        duplicates = self.registry.duplicates(self.now)
        self.assertEqual(list(duplicates), [3])
        self.assertEqual([board.serial for board in duplicates[3]], ["112233445566", "aabbccddeeff"])
        # The replaced board is switched off: no conflict anymore
        self.registry.seen(3, "112233445566", "10.0.0.3", "1.1", now=self.now + 200)
        self.assertEqual(self.registry.duplicates(self.now + 200), {})

    def test_update_outcome(self):
        finished = self.now

        def board(machine_id, seen_after, known=True):
            return SeenBoard("aabbccddeeff", machine_id, "10.0.0.9", "1.1", 0, finished + seen_after, known)

        # Not seen since the upload, or seen while it was still running the previous firmware
        self.assertEqual(update_outcome(None, 3, finished, finished + 60), BoardRegistry.RESTARTING)
        self.assertEqual(update_outcome(board(3, -5), 3, finished, finished + 60), BoardRegistry.RESTARTING)
        self.assertEqual(update_outcome(board(3, 5), 3, finished, finished + 60), BoardRegistry.RESTARTING)
        # Back under the same machine
        self.assertEqual(update_outcome(board(3, 40), 3, finished, finished + 60), BoardRegistry.BACK)
        # The new firmware lost the machine ID, or holds another one
        self.assertEqual(update_outcome(board(0, 40, known=False), 3, finished, finished + 60), BoardRegistry.MOVED)
        self.assertEqual(update_outcome(board(1, 40), 3, finished, finished + 60), BoardRegistry.MOVED)
        # Never came back
        late = finished + BoardRegistry.BACK_TIMEOUT_S + 1
        self.assertEqual(update_outcome(None, 3, finished, late), BoardRegistry.MISSING)
        self.assertEqual(update_outcome(board(3, 5), 3, finished, late), BoardRegistry.MISSING)
        # A late return is still a return
        self.assertEqual(update_outcome(board(3, 900), 3, finished, finished + 1000), BoardRegistry.BACK)


class TestMapper(unittest.TestCase):
    """Messages of the boards, without a broker."""

    def setUp(self):
        self.registry = Registry()
        patcher = patch("FabOMatic.logic.MsgMapper.board_registry", self.registry)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db = get_simple_db()
        self.mqtt = FakeMQTT()
        self.mapper = MsgMapper(self.mqtt, self.db)
        self.mapper.registerHandlers()
        with self.db.getSession() as session:
            self.machine_id = self.db.getMachineRepository(session).get_all()[0].machine_id

    def test_board_without_machine_is_listed_and_gets_no_reply(self):
        alive = AliveQuery(BUILD + ",1.1", "10.0.0.9", "aabbccddeeff", 1000)
        self.assertTrue(self.mapper.messageReceived(0, alive))
        self.assertEqual(self.mqtt.replies, [], "A board without machine must not be told that its ID is invalid")
        (board,) = self.registry.unassigned()
        self.assertEqual((board.serial, board.ip_address, board.fw_version), ("aabbccddeeff", "10.0.0.9", BUILD + ",1.1"))
        # It cannot do anything else
        self.assertFalse(self.mapper.messageReceived(0, MachineQuery()))
        self.assertEqual(self.mqtt.replies, [])

    def test_board_of_a_deleted_machine_is_listed_again(self):
        # The machine is deleted from the web interface while its board keeps announcing itself (audit M2)
        alive = AliveQuery(BUILD + ",1.1", "10.0.0.9", "aabbccddeeff", 1000)
        with self.db.getSession() as session:
            machine = Machine(machine_name="TO DELETE", machine_type_id=session.query(Machine).first().machine_type_id)
            session.add(machine)
            session.commit()
            deleted_id = machine.machine_id
        self.mapper.messageReceived(deleted_id, alive)
        self.assertEqual(self.registry.unassigned(), [])

        with self.db.getSession() as session:
            session.delete(session.get(Machine, deleted_id))
            session.commit()
        self.mqtt.replies.clear()

        self.mapper.messageReceived(deleted_id, alive)  # used to raise ValueError: Invalid machine
        self.assertEqual([board.serial for board in self.registry.unassigned()], ["aabbccddeeff"])
        self.assertEqual(self.mqtt.replies, [(deleted_id, {"request_ok": False, "message": "Invalid machine ID"})])
        self.assertIsNone(self.mapper.getMachineLogic(deleted_id))

        # The other machines are not affected, and a machine created later with this ID works
        self.assertIsNotNone(self.mapper.getMachineLogic(self.machine_id))
        self.assertIs(self.mapper.getMachineLogic(self.machine_id), self.mapper.getMachineLogic(self.machine_id))
        with self.db.getSession() as session:
            session.add(Machine(machine_id=deleted_id, machine_name="AGAIN", machine_type_id=1))
            session.commit()
        self.mapper.messageReceived(deleted_id, alive)
        self.assertEqual(self.registry.unassigned(), [])

    def test_board_of_a_machine_is_registered(self):
        alive = AliveQuery(BUILD + ",1.1", "10.0.0.9", "aabbccddeeff", 1000)
        self.mapper.messageReceived(self.machine_id, alive)
        self.assertEqual(self.registry.unassigned(), [])
        self.assertEqual([board.serial for board in self.registry.online_for(self.machine_id)], ["aabbccddeeff"])
        with self.db.getSession() as session:
            boards = [board for board in self.db.getBoardsRepository(session).get_all() if board.serial == "aabbccddeeff"]
            self.assertEqual([board.machine_id for board in boards], [self.machine_id])

    def test_board_of_an_unknown_machine_is_listed(self):
        self.mapper.messageReceived(9999, AliveQuery("1.1", "10.0.0.9", "aabbccddeeff", 1000))
        self.assertEqual([board.machine_id for board in self.registry.unassigned()], [9999])

    def test_assign_is_sent_where_the_board_listens(self):
        self.mapper.messageReceived(0, AliveQuery("1.1", "10.0.0.9", "aabbccddeeff", 1000))
        self.assertTrue(self.mapper.assignBoard("aabbccddeeff", self.machine_id))
        self.assertEqual(
            self.mqtt.requests,
            [(0, {"request_type": "assign", "serial": "aabbccddeeff", "machine_id": self.machine_id})],
        )
        # A board with a wrong machine listens to the topic of that machine
        self.mapper.messageReceived(9999, AliveQuery("1.1", "10.0.0.8", "112233445566", 1000))
        self.assertTrue(self.mapper.assignBoard("112233445566", self.machine_id))
        self.assertEqual(self.mqtt.requests[-1][0], 9999)

    def test_assign_failures(self):
        self.assertFalse(self.mapper.assignBoard("aabbccddeeff", self.machine_id), "Unknown board")
        self.mapper.messageReceived(0, AliveQuery("1.1", "10.0.0.9", "aabbccddeeff", 1000))
        self.mqtt.connected = False
        self.assertFalse(self.mapper.assignBoard("aabbccddeeff", self.machine_id), "Broker offline")
        self.assertEqual(self.mqtt.requests, [])

    def test_request_format(self):
        request = AssignRequest("aabbccddeeff", 12)
        self.assertEqual(
            json.loads(request.serialize()), {"request_type": "assign", "serial": "aabbccddeeff", "machine_id": 12}
        )
        again = AssignRequest.deserialize(request.serialize())
        self.assertEqual((again.serial, again.machine_id), ("aabbccddeeff", 12))

    def test_moved_board_leaves_its_previous_machine(self):
        with self.db.getSession() as session:
            machines = self.db.getMachineRepository(session).get_all()
            first, second = machines[0].machine_id, machines[1].machine_id
        self.mapper.messageReceived(first, AliveQuery("1.1", "10.0.0.9", "aabbccddeeff", 1000))
        self.mapper.messageReceived(second, AliveQuery("1.1", "10.0.0.9", "aabbccddeeff", 1000))
        with self.db.getSession() as session:
            boards = [board for board in self.db.getBoardsRepository(session).get_all() if board.serial == "aabbccddeeff"]
            self.assertEqual([board.machine_id for board in boards], [second])


class TestBoardsWeb(WebTestCase):
    """System page and assignment route. Nothing goes to a broker."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = time()
        with cls.db.getSession() as session:
            session.get(Machine, 1).last_seen = now
            session.add_all(
                [
                    Machine(machine_id=2, machine_name="PRINTER 1", machine_type_id=1, last_seen=now),
                    Machine(machine_id=3, machine_name="DRILL 1", machine_type_id=1, last_seen=now),
                    Board(board_id=2, machine_id=2, ip_address="10.0.0.2", fw_version=BUILD + ",1.0", last_seen=now,
                          serial="222222222222"),
                ]
            )
            session.commit()

    def setUp(self):
        self.registry = Registry()
        self.mqtt = FakeMQTT()
        self.mapper = MsgMapper(self.mqtt, self.db)
        for target in ["FabOMatic.logic.MsgMapper.board_registry", "FabOMatic.web.routes_boards.board_registry"]:
            patcher = patch(target, self.registry)
            patcher.start()
            self.addCleanup(patcher.stop)
        previous = app.backend
        app.backend = SimpleNamespace(connected=True, getMapper=lambda: self.mapper)
        self.addCleanup(setattr, app, "backend", previous)

    def assign(self, serial, machine_id, credentials=ADMIN):
        client = self.client(credentials)
        response = client.post("/boards/assign", data={"serial": serial, "machine_id": machine_id})
        return response, client.get("/system").data.decode() if response.status_code == 302 else ""

    def test_needs_admin(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False)
        self.assertEqual(self.client().post("/boards/assign").status_code, 401)
        self.assertEqual(self.assign("aabbccddeeff", 3, STAFF)[0].status_code, 403)
        self.assertEqual(self.client(ADMIN).get("/boards/assign").status_code, 405)
        self.assertEqual(self.mqtt.requests, [])

    def test_system_page_without_board_to_configure(self):
        page = self.client(ADMIN).get("/system").data.decode()
        self.assertNotIn("boards-to-configure", page)

    def test_system_page_lists_boards_without_machine(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", BUILD + ",1.1", known_machine=False)
        self.registry.seen(77, "ccccccccdddd", "10.0.0.7", BUILD + ",1.1", known_machine=False)
        page = self.client(ADMIN).get("/system").data.decode()
        for text in ["boards-to-configure", "aabbccddeeff", "10.0.0.9", "ccccccccdddd", "#77", "DRILL 1 (#3)"]:
            self.assertIn(text, page)

    def test_system_page_lists_machines_claimed_twice(self):
        self.registry.seen(2, "222222222222", "10.0.0.2", "1.1")
        self.registry.seen(2, "aabbccddeeff", "10.0.0.9", "1.1")
        page = self.client(ADMIN).get("/system").data.decode()
        section = page[page.index("boards-to-configure"):page.index("Boards List Section")]
        for text in ["PRINTER 1", "222222222222", "aabbccddeeff"]:
            self.assertIn(text, section)

    def test_system_page_offers_another_machine_to_online_boards(self):
        """A board which already has a machine can be given another one from the boards list."""
        page = self.client(ADMIN).get("/system").data.decode()
        boards_list = page[page.index("Boards List Section"):]
        self.assertNotIn('name="serial"', boards_list)

        self.registry.seen(2, "222222222222", "10.0.0.2", "1.1")
        page = self.client(ADMIN).get("/system").data.decode()
        self.assertNotIn("boards-to-configure", page)
        boards_list = page[page.index("Boards List Section"):]
        self.assertIn('name="serial" value="222222222222"', boards_list)
        self.assertIn("DRILL 1 (#3)", boards_list)

        response, _page = self.assign("222222222222", 3)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.mqtt.requests, [(2, {"request_type": "assign", "serial": "222222222222", "machine_id": 3})]
        )

    def test_assign(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False)
        response, page = self.assign("aabbccddeeff", 3)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.mqtt.requests, [(0, {"request_type": "assign", "serial": "aabbccddeeff", "machine_id": 3})]
        )
        self.assertIn("DRILL 1", page)

    def test_assign_refused(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False)
        self.registry.seen(0, "000000000001", "10.0.0.8", "1.1", known_machine=False, now=time() - 3600)
        self.registry.seen(2, "222222222222", "10.0.0.2", "1.1")
        self.registry.seen(1, "111111111111", "10.0.0.1", "1.1")
        cases = {
            "unknown board": ("ffffffffffff", 3),
            "offline board": ("000000000001", 3),
            "unknown machine": ("aabbccddeeff", 999),
            "no machine": ("aabbccddeeff", ""),
            "machine 0": ("aabbccddeeff", 0),
            "machine with another board online": ("aabbccddeeff", 2),
            "board driving a machine in use": ("111111111111", 3),  # see the open use of WebTestCase
        }
        for name, (serial, machine_id) in cases.items():
            with self.subTest(name):
                response, _page = self.assign(serial, machine_id)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.mqtt.requests, [])

    def test_assign_replaces_a_board_which_is_off(self):
        # The previous board of the printer is in the database but does not announce itself anymore
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False)
        self.assign("aabbccddeeff", 2)
        self.assertEqual(len(self.mqtt.requests), 1)

    def test_assign_when_the_broker_is_down(self):
        self.registry.seen(0, "aabbccddeeff", "10.0.0.9", "1.1", known_machine=False)
        self.mqtt.connected = False
        response, _page = self.assign("aabbccddeeff", 3)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.mqtt.requests, [])

    def test_firmware_update_reports_what_the_board_did_next(self):
        uploads = []
        manager = OTAManager(lambda host, image, password, port, progress: uploads.append(host))
        with patch("FabOMatic.web.routes_boards.ota_manager", manager):
            header = bytearray(24)
            header[0] = 0xE9
            image = bytes(header) + b"\x00" + BUILD.encode() + b"\x00" + bytes(2000)
            client = self.client(ADMIN)
            with self.db.getSession() as session:
                self.assertEqual(session.query(Use).filter(Use.machine_id == 2, Use.end_timestamp.is_(None)).count(), 0)
            response = client.post(
                "/boards/ota",
                data={"board_id": ["2"], "firmware": (io.BytesIO(image), "firmware.bin")},
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 302)
            manager.wait(5)
            self.assertEqual(uploads, ["10.0.0.2"])

            def job():
                return client.get("/boards/ota/status").get_json()["jobs"][0]

            self.assertEqual((job()["serial"], job()["state"], job()["outcome"]), ("222222222222", "success", "restarting"))
            finished = job()["finished_at"]
            margin = BoardRegistry.REBOOT_MARGIN_S + 1
            self.registry.seen(2, "222222222222", "10.0.0.2", BUILD + ",1.1", now=finished + margin)
            self.assertEqual((job()["outcome"], job()["back_as"]), ("back", 2))
            self.registry.seen(0, "222222222222", "10.0.0.2", BUILD + ",1.1", known_machine=False, now=finished + margin)
            self.assertEqual((job()["outcome"], job()["back_as"]), ("moved", 0))
            self.registry.seen(3, "222222222222", "10.0.0.2", BUILD + ",1.1", now=finished + margin)
            self.assertEqual((job()["outcome"], job()["back_as"]), ("moved", 3))


if __name__ == "__main__":
    unittest.main()
