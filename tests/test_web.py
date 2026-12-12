""" Test the web application routes through Flask's test client. """

# pylint: disable=missing-function-docstring,missing-class-docstring,missing-module-docstring

import gc
import io
import json
import os
import re
import unittest
from time import time
from types import SimpleNamespace
from unittest.mock import patch

from tests.common import get_empty_test_db  # must come first: switches FabConfig to the test settings
from FabOMatic.conf import FabConfig
from FabOMatic.database.models import (
    Authorization,
    Board,
    Intervention,
    Machine,
    MachineType,
    Maintenance,
    Role,
    Use,
    User,
)
from FabOMatic.logic.BoardOTA import OTAManager
from FabOMatic.logic.MachineLogic import MachineLogic
from FabOMatic.mqtt.MQTTInterface import MQTTInterface
from FabOMatic.web import webapplication

app = webapplication.app

ADMIN = ("admin@test.org", "pw")
STAFF = ("staff@test.org", "pw")  # authorize_all but not backend_admin

LIST_PAGES = [
    "/users",
    "/machines",
    "/view_uses",
    "/authorizations",
    "/maintenances",
    "/interventions",
    "/roles",
    "/machinetypes",
    "/settings",
    "/boards/ota",
]
FORM_PAGES = [
    "/users/add",
    "/users/edit/1",
    "/users/delete/1",
    "/machines/add",
    "/machines/edit/1",
    "/machines/delete/1",
    "/machines/history/1",
    "/add_use",
    "/delete_use/1",
    "/authorizations/add",
    "/authorizations/bulkadd",
    "/maintenances/add",
    "/maintenances/edit/1",
    "/interventions/add",
    "/roles/add",
    "/roles/edit/2",
    "/machinetypes/add",
    "/machinetypes/edit/1",
]


class WebTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = get_empty_test_db()
        MachineLogic.database = cls.db
        with cls.db.getSession() as session:
            session.add_all(
                [
                    Role(role_id=1, role_name="admins", authorize_all=True, maintenance=True, backend_admin=True),
                    Role(role_id=2, role_name="staff", authorize_all=True),
                    Role(role_id=3, role_name="members"),
                    MachineType(type_id=1, type_name="laser"),
                    Machine(machine_id=1, machine_name="LASER 1", machine_type_id=1, machine_hours=10),
                    Maintenance(maintenance_id=1, machine_id=1, hours_between=5, description="clean lens"),
                ]
            )
            session.commit()
            users = [
                User(user_id=1, name="Ada", surname="Admin", role_id=1, email=ADMIN[0], card_UUID="aaaaaaaa"),
                User(user_id=2, name="Stan", surname="Staff", role_id=2, email=STAFF[0]),
                User(user_id=3, name="Gone", surname="User", role_id=1, email="gone@test.org", deleted=True),
                User(user_id=4, name="Nopass", surname="Admin", role_id=1, email="nopass@test.org"),
                User(user_id=5, name="Leaving", surname="Admin", role_id=1, email="leaving@test.org"),
            ]
            users[4].set_password("pw")
            for user in users[:3]:
                user.set_password("pw")
            session.add_all(users)
            now = time()
            session.add(Use(use_id=1, user_id=1, machine_id=1, start_timestamp=now - 7200, last_seen=now - 3600,
                            end_timestamp=now - 3600))
            session.add(Use(use_id=2, user_id=1, machine_id=1, start_timestamp=now - 600, last_seen=now))
            session.commit()
        # The test database file is re-created by every test module: drop pooled connections to the old file.
        webapplication.engine.dispose()
        app.backend = SimpleNamespace(connected=True)
        # Tests post without loading the form first. TestCsrf covers the token.
        app.config["CSRF_ENABLED"] = False

    @classmethod
    def tearDownClass(cls):
        webapplication.engine.dispose()

    def client(self, credentials=None):
        client = app.test_client()
        if credentials:
            response = client.post("/login", data={"email": credentials[0], "password": credentials[1]})
            self.assertEqual(response.status_code, 302)
        return client


class TestWebAccess(WebTestCase):
    def test_public_pages(self):
        client = self.client()
        for url in ["/", "/about", "/login", "/forgot_password", "/language/it", "/language/en"]:
            self.assertLess(client.get(url).status_code, 400, url)

    def test_anonymous_is_rejected(self):
        client = self.client()
        for url in LIST_PAGES + FORM_PAGES + ["/system", "/download_db", "/users/export", "/boards/ota/status"]:
            self.assertEqual(client.get(url).status_code, 401, url)

    def test_non_admin_is_forbidden(self):
        client = self.client(STAFF)
        for url in LIST_PAGES + FORM_PAGES + ["/system", "/download_db", "/users/export", "/boards/ota/status"]:
            self.assertEqual(client.get(url).status_code, 403, url)

    def test_system_actions_need_post_and_admin(self):
        # Never POST these as an admin: they really reboot / upgrade / restart the host
        for url in ["/reboot", "/update_app", "/restart_app", "/machines/start/1", "/machines/stop/1"]:
            self.assertEqual(self.client(ADMIN).get(url).status_code, 405, url)
            self.assertEqual(self.client().post(url).status_code, 401, url)
            self.assertEqual(self.client(STAFF).post(url).status_code, 403, url)

    def test_deleted_or_disabled_user_is_locked_out(self):
        client = self.client()
        client.post("/login", data={"email": "gone@test.org", "password": "pw"})
        self.assertEqual(client.get("/users").status_code, 401)

        client = self.client(("leaving@test.org", "pw"))
        self.assertEqual(client.get("/users").status_code, 200)
        with self.db.getSession() as session:
            session.get(User, 5).disabled = True
            session.commit()
        self.assertEqual(client.get("/users").status_code, 401, "Open session must end when the user is disabled")

    def test_login_without_password_set(self):
        # Users created from the web UI have no password hash until they reset it
        for email in ["nopass@test.org", ""]:
            response = self.client().post("/login", data={"email": email, "password": "x"})
            self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_login_page_is_mobile_friendly(self):
        client = self.client()
        client.get("/language/it")
        page = client.post("/login", data={"email": ADMIN[0], "password": "wrong"}, follow_redirects=True).data
        self.assertIn(b'<html lang="it">', page)
        self.assertIn(b'name="viewport"', page)
        self.assertIn(b'type="email"', page)
        self.assertIn(b"alert-danger", page, "Errors must not look like warnings")
        self.assertIn(b"Torna al login", client.get("/forgot_password").data)

    def test_edit_pages_are_translated(self):
        client = self.client(ADMIN)
        client.get("/language/it")
        machine = client.get("/machines/edit/1").data.decode()
        for text in ["Modifica macchina", "Nome macchina", "Ore di funzionamento", "Aggiorna macchina"]:
            self.assertIn(text, machine)
        self.assertNotIn("Cumulated hours", machine)
        self.assertIn("Autorizza tutto", client.get("/roles/edit/2").data.decode())

    def test_machine_history_is_a_table(self):
        page = self.client(ADMIN).get("/machines/history/1").data
        self.assertIn(b"<table", page)
        self.assertEqual(page.count(b"<th>"), 4, "Column titles belong in the header, not in every row")

    def test_dashboard_details_and_menu_depend_on_user(self):
        anonymous = self.client().get("/about").data
        self.assertIn(b"LASER 1", anonymous)
        self.assertNotIn(b"<strong>Ada</strong>", anonymous, "Public dashboard must not name the current user")
        self.assertIn(b"<strong>Ada</strong>", self.client(ADMIN).get("/about").data)

        staff = self.client(STAFF).get("/about").data
        self.assertNotIn(b'href="/users"', staff, "Menu must not offer pages that answer 403")
        self.assertIn(b'href="/users"', self.client(ADMIN).get("/about").data)

    def test_login_logout(self):
        client = self.client()
        response = client.post("/login", data={"email": ADMIN[0], "password": "wrong"})
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(client.get("/users").status_code, 401)

        client = self.client(ADMIN)
        self.assertEqual(client.get("/users").status_code, 200)
        client.get("/logout")
        self.assertEqual(client.get("/users").status_code, 401)

    def test_admin_pages_render(self):
        client = self.client(ADMIN)
        for url in LIST_PAGES + FORM_PAGES:
            self.assertEqual(client.get(url).status_code, 200, url)

    def test_system_page_and_export(self):
        client = self.client(ADMIN)
        pypi = SimpleNamespace(json=lambda: {"info": {"version": "9.9.9"}})
        with patch("FabOMatic.web.routes_system.requests.get", return_value=pypi):
            response = client.get("/system")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"9.9.9", response.data)
        self.assertEqual(client.get("/users/export").status_code, 200)
        with patch("FabOMatic.web.routes_system.requests.get", side_effect=OSError("offline")):
            self.assertEqual(client.get("/system").status_code, 200, "System page must work without internet")

    def test_unknown_id_is_404(self):
        client = self.client(ADMIN)
        for url in ["/users/edit/999", "/machines/edit/999", "/interventions/edit/999", "/delete_use/999"]:
            self.assertEqual(client.get(url).status_code, 404, url)

    def test_unknown_language_is_ignored(self):
        client = self.client()
        client.get("/language/it")
        client.get("/language/xx")
        page = client.get("/login")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'lang="it"', page.data, "The language chosen before must be kept")
        # A session cookie written by an older version can still hold an unknown language
        with client.session_transaction() as flask_session:
            flask_session["language"] = "xx"
        self.assertEqual(client.get("/login").status_code, 200)

    def test_database_restore_checks_extension(self):
        upload = {"db_file": (io.BytesIO(b"not a database"), "notes.txt")}
        self.client(ADMIN).post("/upload_db", data=upload, content_type="multipart/form-data")
        with open(FabConfig.getDatabaseUrl().replace("sqlite:///", ""), "rb") as db_file:
            self.assertEqual(db_file.read(15), b"SQLite format 3")


class TestWebCrud(WebTestCase):
    def test_user_lifecycle(self):
        client = self.client(ADMIN)
        form = {"name": "New", "surname": "Member", "email": "", "role_id": "3", "card_UUID": "0badf00d"}
        client.post("/users/create", data=form)
        with self.db.getSession() as session:
            user = session.query(User).filter_by(card_UUID="0badf00d").one()
            user_id = user.user_id
            self.assertFalse(user.disabled)

        # Same card on a second user, and malformed cards, are refused
        client.post("/users/create", data={**form, "name": "Clone"})
        client.post("/users/create", data={**form, "name": "Bad", "card_UUID": "xyz"})
        with self.db.getSession() as session:
            self.assertEqual(session.query(User).filter(User.name.in_(["Clone", "Bad"])).count(), 0)

        client.post("/users/update", data={**form, "user_id": user_id, "name": "Renamed", "disabled": "on"})
        client.post(f"/users/delete/{user_id}")
        with self.db.getSession() as session:
            user = session.get(User, user_id)
            self.assertEqual(user.name, "Renamed")
            self.assertTrue(user.disabled)
            self.assertTrue(user.deleted)
            self.assertIsNone(user.card_UUID, "Card must be released when the user is deleted")

    def test_manual_use_updates_machine_hours(self):
        client = self.client(ADMIN)
        form = {"user_id": "1", "machine_id": "1", "start_timestamp": "2026-01-01T10:00"}
        client.post("/add_use", data={**form, "end_timestamp": "2026-01-01T09:00"})  # ends before it starts
        with self.db.getSession() as session:
            before = session.get(Machine, 1).machine_hours
            count = session.query(Use).count()

        client.post("/add_use", data={**form, "end_timestamp": "2026-01-01T12:00"})
        with self.db.getSession() as session:
            self.assertEqual(session.query(Use).count(), count + 1)
            self.assertAlmostEqual(session.get(Machine, 1).machine_hours, before + 2)
            use_id = session.query(Use).order_by(Use.use_id.desc()).first().use_id

        client.post(f"/delete_use/{use_id}", data={"correctTotal": "on"})
        with self.db.getSession() as session:
            self.assertEqual(session.query(Use).count(), count)
            self.assertAlmostEqual(session.get(Machine, 1).machine_hours, before)

    def test_manual_use_without_end_time(self):
        client = self.client(ADMIN)
        with self.db.getSession() as session:
            session.add(Machine(machine_id=5, machine_name="OPEN", machine_type_id=1, machine_hours=0))
            session.commit()
        form = {"user_id": "1", "machine_id": "5", "start_timestamp": "2026-01-01T10:00", "end_timestamp": ""}
        self.assertEqual(client.post("/add_use", data=form).status_code, 302)
        with self.db.getSession() as session:
            use = session.query(Use).filter_by(machine_id=5).one()
            self.assertIsNone(use.end_timestamp)
            self.assertEqual(session.get(Machine, 5).machine_hours, 0)
        self.assertEqual(client.get(f"/delete_use/{use.use_id}").status_code, 200)

    def test_history_start_time_filter(self):
        client = self.client(ADMIN)
        self.assertGreater(client.get("/view_uses?start_time=2020-01-01T00:00").data.count(b"/delete_use/"), 0)
        response = client.get("/view_uses?start_time=2999-01-01T00:00")
        self.assertEqual(response.data.count(b"/delete_use/"), 0)
        self.assertIn(b'value="2999-01-01T00:00"', response.data, "Filter value must stay in the form")
        self.assertEqual(client.get("/view_uses?start_time=garbage").status_code, 200)

    def test_interventions_list_shows_most_recent(self):
        with self.db.getSession() as session:
            session.add_all(
                [Intervention(maintenance_id=1, machine_id=1, user_id=1, timestamp=1000.0 + i) for i in range(501)]
            )
            session.commit()
            newest = session.query(Intervention).order_by(Intervention.timestamp.desc()).first().intervention_id
        response = self.client(ADMIN).get("/interventions")
        self.assertIn(f"/interventions/delete/{newest}\"".encode(), response.data)

    def test_stop_without_start_counts_hours_once(self):
        # Typical of messages replayed by a board after it was offline
        with self.db.getSession() as session:
            session.add(Machine(machine_id=7, machine_name="REPLAY", machine_type_id=1, machine_hours=0))
            session.commit()
            for _ in range(2):  # the second message is a duplicate and must be ignored
                self.db.getUseRepository(session).endUse(7, session.get(User, 1), 3600, True)
            self.assertAlmostEqual(session.get(Machine, 7).machine_hours, 1.0)
            self.assertEqual(session.query(Use).filter_by(machine_id=7).count(), 1)

    def test_malformed_mqtt_message_is_ignored(self):
        # An exception escaping on_message kills paho's network thread
        received = []
        mqtt = MQTTInterface()
        mqtt.setMessageCallback(lambda machine, query: received.append(query))
        for payload in [b'{"action":"alive"}', b"5", b"[]", b"\xff", b'{"action":"checkmachine"}']:
            mqtt._onMessage(None, None, SimpleNamespace(topic="machine/1", payload=payload))
        self.assertEqual(len(received), 1)

    def test_bulk_authorizations_are_idempotent(self):
        client = self.client(ADMIN)
        for _ in range(2):
            response = client.post("/authorizations/bulkadd", data={"machine_id": "1", "user_ids": ["1", "2"]})
            self.assertEqual(response.status_code, 302)
        response = client.get("/authorizations?machine=1")
        self.assertEqual(response.data.count(b"/authorizations/delete/"), 2)

    def test_reserved_role_is_protected(self):
        client = self.client(ADMIN)
        with self.db.getSession() as session:
            session.add(Role(role_id=9, role_name="reserved", reserved=True))
            session.commit()
        client.post("/roles/edit/9", data={"role_name": "hacked"})
        client.post("/roles/delete/9")
        with self.db.getSession() as session:
            self.assertEqual(session.get(Role, 9).role_name, "reserved")

    def test_duplicate_role_name_is_refused(self):
        client = self.client(ADMIN)
        client.get("/language/en")
        page = client.post("/roles/add", data={"role_name": "staff"})
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"already exists", page.data)
        page = client.post("/roles/edit/3", data={"role_name": "staff"}, follow_redirects=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"already exists", page.data)
        with self.db.getSession() as session:
            self.assertEqual(session.query(Role).filter_by(role_name="staff").count(), 1)
            self.assertEqual(session.get(Role, 3).role_name, "members")
        # The session is usable again after the refused change
        self.assertEqual(client.get("/roles").status_code, 200)

    def test_role_in_use_cannot_be_deleted(self):
        client = self.client(ADMIN)
        client.get("/language/en")
        page = client.post("/roles/delete/2", follow_redirects=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"still assigned to users", page.data)
        with self.db.getSession() as session:
            self.assertIsNotNone(session.get(Role, 2))
            self.assertEqual(session.get(User, 2).role_id, 2)

    def test_unused_role_can_be_deleted(self):
        client = self.client(ADMIN)
        client.post("/roles/add", data={"role_name": "temporary"})
        with self.db.getSession() as session:
            role_id = session.query(Role).filter_by(role_name="temporary").one().role_id
        client.post(f"/roles/delete/{role_id}")
        with self.db.getSession() as session:
            self.assertIsNone(session.get(Role, role_id))

    def test_maintenance_validation(self):
        client = self.client(ADMIN)
        form = {"description": "oil", "machine_id": "1", "lcd_message": "OIL", "instructions_url": ""}
        for hours in ["-1", "abc"]:
            client.post("/maintenances/add", data={**form, "hours_between": hours})
        client.post("/maintenances/add", data={**form, "hours_between": "12.5"})
        with self.db.getSession() as session:
            self.assertEqual([m.hours_between for m in session.query(Maintenance).filter_by(description="oil")], [12.5])


class TestDatabaseConnections(WebTestCase):
    def test_requests_return_their_connections(self):
        """A route that does not close its session must not keep a connection out of the pool."""
        client = self.client(ADMIN)
        gc.disable()  # the garbage collector must not be what gives the connections back
        try:
            for _ in range(3):
                for url in LIST_PAGES + FORM_PAGES + ["/", "/about"]:
                    self.assertLess(client.get(url).status_code, 400, url)
                    self.assertEqual(webapplication.engine.pool.checkedout(), 0, url)
        finally:
            gc.enable()


class TestBoardsOTA(WebTestCase):
    """Firmware update page. The uploads themselves are tested in test_ota.py: here nothing goes on the network."""

    BUILD = "hardware-rev0-it_IT"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = time()
        with cls.db.getSession() as session:
            session.get(Machine, 1).last_seen = now  # online, but in use (see the open use of WebTestCase)
            session.add_all(
                [
                    Machine(machine_id=2, machine_name="PRINTER 1", machine_type_id=1, last_seen=now),
                    Machine(machine_id=3, machine_name="DRILL 1", machine_type_id=1, last_seen=now - 3600),
                    Machine(machine_id=4, machine_name="CNC 1", machine_type_id=1, last_seen=now),
                    Board(board_id=1, machine_id=1, ip_address="10.0.0.1", fw_version=cls.BUILD + ",1.0", last_seen=now),
                    Board(board_id=2, machine_id=2, ip_address="10.0.0.2", fw_version=cls.BUILD + ",1.0", last_seen=now),
                    Board(board_id=3, machine_id=3, ip_address="10.0.0.3", fw_version=cls.BUILD + ",1.0", last_seen=now),
                    Board(board_id=4, machine_id=4, ip_address="10.0.0.4", fw_version="0.6.7", last_seen=now),
                ]
            )
            session.commit()

    def setUp(self):
        self.uploads = []
        self.manager = OTAManager(lambda host, image, password, port, progress: self.uploads.append((host, password)))
        patcher = patch("FabOMatic.web.routes_boards.ota_manager", self.manager)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def image(build=BUILD):
        header = bytearray(24)
        header[0] = 0xE9
        return bytes(header) + b"\x00" + build.encode() + b"\x00" + bytes(2000)

    def start(self, boards, data=None, credentials=ADMIN, **form):
        if data is None:
            data = self.image()
        form = {"board_id": [str(board) for board in boards], **form}
        if data is not False:
            form["firmware"] = (io.BytesIO(data), "firmware.bin")
        response = self.client(credentials).post("/boards/ota", data=form, content_type="multipart/form-data")
        self.manager.wait(5)
        return response

    def test_start_needs_admin(self):
        self.assertEqual(self.client().post("/boards/ota").status_code, 401)
        self.assertEqual(self.start([2], credentials=STAFF).status_code, 403)
        self.assertEqual(self.uploads, [])

    def test_page_lists_boards(self):
        page = self.client(ADMIN).get("/boards/ota").data.decode()
        for name in ["LASER 1", "PRINTER 1", "DRILL 1", "10.0.0.2"]:
            self.assertIn(name, page)

    def test_status(self):
        status = self.client(ADMIN).get("/boards/ota/status").get_json()
        self.assertFalse(status["busy"])
        boards = {board["board_id"]: board for board in status["boards"]}
        self.assertEqual((boards[1]["online"], boards[1]["in_use"], boards[1]["selectable"]), (True, True, False))
        self.assertEqual((boards[2]["online"], boards[2]["in_use"], boards[2]["selectable"]), (True, False, True))
        self.assertEqual((boards[3]["online"], boards[3]["selectable"]), (False, False))

    def test_update_of_an_idle_online_board(self):
        response = self.start([2], password="s3cret")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.uploads, [("10.0.0.2", "s3cret")])
        status = self.client(ADMIN).get("/boards/ota/status").get_json()
        self.assertEqual([(job["machine_name"], job["state"]) for job in status["jobs"]], [("PRINTER 1", "success")])
        self.assertNotIn("s3cret", str(status))

    def test_password_of_the_configuration_is_the_default(self):
        settings = {**FabConfig.loadSettings(), "ota": {"password": "configured", "port": 3232}}
        with patch.object(FabConfig, "loadSettings", return_value=settings):
            self.start([2])
            self.start([2], password="typed")
        self.assertEqual(self.uploads, [("10.0.0.2", "configured"), ("10.0.0.2", "typed")])

    def test_refused_requests(self):
        cases = {
            "machine in use": self.start([1]),
            "board offline": self.start([3]),
            "one bad board refuses all": self.start([2, 3]),
            "unknown board": self.start([99]),
            "no board": self.start([]),
            "no file": self.start([2], data=False),
            "not a firmware": self.start([2], data=b"SQLite format 3\x00" + bytes(100)),
            "other build": self.start([2], data=self.image("hardware-rev0-en_US")),
            "build of the board unknown": self.start([4]),
        }
        for case, response in cases.items():
            self.assertEqual(response.status_code, 302, case)
        self.assertEqual(self.uploads, [])
        self.assertEqual(self.manager.status()["jobs"], [])

    def test_other_build_can_be_forced(self):
        self.start([2, 4], data=self.image("hardware-rev0-en_US"), force="on")
        self.assertEqual([host for host, _password in self.uploads], ["10.0.0.2", "10.0.0.4"])

    def test_forcing_does_not_update_a_machine_in_use(self):
        self.start([1], force="on")
        self.assertEqual(self.uploads, [])

    def test_settings_page_does_not_show_the_password(self):
        settings = {**FabConfig.loadSettings(), "ota": {"password": "configured", "port": 3232}}
        with patch.object(FabConfig, "loadSettings", return_value=settings):
            self.assertNotIn(b"configured", self.client(ADMIN).get("/settings").data)


class TestMachineTypeDeletion(WebTestCase):
    """A machine type in use cannot be deleted: its machines would lose their type (audit M1)."""

    def test_type_in_use_is_kept(self):
        client = self.client(ADMIN)
        response = client.post("/machinetypes/delete/1", follow_redirects=True)
        self.assertIn(b"LASER 1", response.data, "The message names the machines of the type")
        self.assertIn(b"alert-danger", response.data)
        with self.db.getSession() as session:
            self.assertIsNotNone(session.get(MachineType, 1))
            self.assertEqual(session.get(Machine, 1).machine_type_id, 1)

        # The machine still answers its board, and still accepts a member with an authorization
        self.assertTrue(json.loads(MachineLogic(1).machineStatus().serialize())["is_valid"])
        with self.db.getSession() as session:
            session.add(User(user_id=60, name="Mem", surname="Ber", role_id=3, card_UUID="bbbbbbbb"))
            session.add(Authorization(user_id=60, machine_id=1))
            session.commit()
        self.assertTrue(json.loads(MachineLogic(1).isAuthorized("bbbbbbbb").serialize())["is_valid"])

    def test_unused_type_is_deleted(self):
        with self.db.getSession() as session:
            session.add(MachineType(type_id=2, type_name="unused"))
            session.commit()
        response = self.client(ADMIN).post("/machinetypes/delete/2", follow_redirects=True)
        self.assertIn(b"alert-success", response.data)
        with self.db.getSession() as session:
            self.assertIsNone(session.get(MachineType, 2))


class TestDatabaseRestore(WebTestCase):
    """Only a database of the application replaces the database in use (audit M4)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        app.backend = SimpleNamespace(connected=True, getDatabase=lambda: cls.db)
        cls.db_file = FabConfig.getDatabaseUrl().replace("sqlite:///", "")

    def setUp(self):
        with open(self.db_file, "rb") as content:
            self.addCleanup(self.put_back, content.read())

    def put_back(self, content):
        """The other test classes use the same database file."""
        webapplication.engine.dispose()
        self.db.dispose()
        with open(self.db_file, "wb") as db_file:
            db_file.write(content)
        for leftover in [self.db_file + ".bak", self.db_file + ".upload"]:
            if os.path.exists(leftover):
                os.remove(leftover)

    def upload(self, content, filename="backup.sqldb"):
        upload = {"db_file": (io.BytesIO(content), filename)}
        client = self.client(ADMIN)
        return client.post("/upload_db", data=upload, content_type="multipart/form-data", follow_redirects=True)

    def backup(self, change=None):
        """Content of a copy of the database in use, after running some SQL on the copy."""
        import shutil
        import sqlite3
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            copy = os.path.join(folder, "copy.sqldb")
            shutil.copyfile(self.db_file, copy)
            connection = sqlite3.connect(copy)
            if change:
                connection.executescript(change)
            connection.commit()
            connection.close()
            with open(copy, "rb") as content:
                return content.read()

    def machine_names(self):
        with self.db.getSession() as session:
            return {machine.machine_name for machine in session.query(Machine)}

    def test_unusable_files_are_refused(self):
        import sqlite3
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            other = os.path.join(folder, "other.sqldb")
            connection = sqlite3.connect(other)
            connection.execute("CREATE TABLE notes (text TEXT)")
            connection.commit()
            connection.close()
            with open(other, "rb") as content:
                other_database = content.read()
        valid = self.backup()
        files = {
            "not a database": b"this is not a database",
            "empty file": b"",
            "database of something else": other_database,
            "truncated": valid[: len(valid) // 2],
            "without schema version": self.backup("DROP TABLE alembic_version"),
            "from a newer version": self.backup("UPDATE alembic_version SET version_num = 'ffffffffffff'"),
            "without users": self.backup("PRAGMA foreign_keys=OFF; DELETE FROM users"),
        }
        for case, content in files.items():
            response = self.upload(content)
            self.assertIn(b"alert-danger", response.data, case)
            self.assertNotIn(b"alert-success", response.data, case)
            self.assertFalse(os.path.exists(self.db_file + ".upload"), case)
            self.assertFalse(os.path.exists(self.db_file + ".bak"), case)
            # The database in use is untouched
            self.assertEqual(self.machine_names(), {"LASER 1"}, case)
            self.assertEqual(self.client(ADMIN).get("/users").status_code, 200, case)

    def test_backup_is_restored(self):
        import sqlite3

        restored = self.backup("INSERT INTO machines (machine_name, machine_type_id, machine_hours, blocked) "
                               "VALUES ('FROM BACKUP', 1, 0, 0)")
        response = self.upload(restored)
        self.assertIn(b"alert-success", response.data)
        self.assertNotIn(b"alert-danger", response.data)
        # Both the web application and the backend read the restored database, without a restart
        self.assertEqual(self.machine_names(), {"LASER 1", "FROM BACKUP"})
        self.assertIn(b"FROM BACKUP", self.client(ADMIN).get("/machines").data)
        previous = sqlite3.connect(self.db_file + ".bak")
        self.addCleanup(previous.close)
        self.assertEqual(
            previous.execute("SELECT machine_name FROM machines").fetchall(),
            [("LASER 1",)],
            "the previous database is kept aside",
        )
        previous.close()
        self.assertFalse(os.path.exists(self.db_file + ".upload"))

    def test_backup_of_an_older_version_is_migrated(self):
        # Before revision f1a2b3c4d5e6 the users had no weekly summary flag
        old = self.backup(
            "ALTER TABLE users DROP COLUMN receive_weekly_summary;"
            "UPDATE alembic_version SET version_num = '3f3f601505a6'"
        )
        response = self.upload(old)
        self.assertIn(b"alert-success", response.data)
        self.assertNotIn(b"alert-danger", response.data)
        self.assertEqual(self.client(ADMIN).get("/users").status_code, 200)
        with self.db.getSession() as session:
            self.assertFalse(session.get(User, 1).receive_weekly_summary)


class TestSecretsStayOnTheServer(WebTestCase):
    """Secrets are not sent to the browser or written in the exports (audit M5)."""

    EXPORTS = ["/users/export", "/uses/export", "/authorizations/export", "/interventions/export"]

    def settings(self):
        settings = FabConfig.loadSettings()
        settings["web"]["secret_key"] = "KEY-WHICH-SIGNS-SESSIONS"
        settings["email"]["password"] = "SMTP-PASSWORD"
        settings["ota"] = {"password": "OTA-PASSWORD", "port": 3232}
        return settings

    def test_settings_page_shows_no_secret(self):
        with patch.object(FabConfig, "loadSettings", return_value=self.settings()):
            page = self.client(ADMIN).get("/settings").data
        for secret in [b"KEY-WHICH-SIGNS-SESSIONS", b"SMTP-PASSWORD", b"OTA-PASSWORD"]:
            self.assertNotIn(secret, page)
        self.assertIn(b'name="web.secret_key"', page)
        self.assertIn(b'name="email.password"', page)

    def save(self, **changes):
        """Post the settings form as the page sends it: secrets empty unless typed."""
        current = self.settings()
        form = {"web.secret_key": "", "email.password": "", "ota.password": "", "email.use_tls": "on"}
        for section in ["database", "MQTT", "web", "email"]:
            for key, value in current[section].items():
                form.setdefault(f"{section}.{key}", value)
        form.update(changes)
        saved = []
        with patch.object(FabConfig, "loadSettings", return_value=current), patch.object(
            FabConfig, "saveSettings", side_effect=lambda settings: saved.append(settings) or (True, "")
        ):
            response = self.client(ADMIN).post("/settings/save", data=form, follow_redirects=True)
        self.assertIn(b"alert-success", response.data)
        return saved[0]

    def test_empty_secret_fields_keep_the_current_values(self):
        saved = self.save(**{"web.default_admin_email": "new@test.org"})
        self.assertEqual(saved["web"]["secret_key"], "KEY-WHICH-SIGNS-SESSIONS")
        self.assertEqual(saved["email"]["password"], "SMTP-PASSWORD")
        self.assertEqual(saved["ota"], {"password": "OTA-PASSWORD", "port": 3232})
        self.assertEqual(saved["web"]["default_admin_email"], "new@test.org")
        self.assertEqual(FabConfig.validateSettings(saved), (True, ""))

    def test_typed_secrets_are_saved(self):
        saved = self.save(**{"web.secret_key": "another key", "email.password": "another password"})
        self.assertEqual(saved["web"]["secret_key"], "another key")
        self.assertEqual(saved["email"]["password"], "another password")
        self.assertEqual(saved["ota"]["password"], "OTA-PASSWORD")

    def test_exports_hold_no_password_hash(self):
        import pyexcel

        with self.db.getSession() as session:
            password_hash = session.get(User, 1).password_hash
        client = self.client(ADMIN)
        for url in self.EXPORTS:
            response = client.get(url)
            self.assertEqual(response.status_code, 200, url)
            book = pyexcel.get_book(file_type="xlsx", file_content=response.data)
            self.assertIn("users", book.sheet_names(), url)
            for name in book.sheet_names():
                rows = list(book[name].rows())
                self.assertNotIn("password_hash", rows[0], url)
                self.assertNotIn(password_hash, [cell for row in rows for cell in row], url)
            users = list(book["users"].rows())
            self.assertEqual(
                users[0],
                ["card_UUID", "deleted", "disabled", "email", "name", "receive_weekly_summary", "role_id", "surname",
                 "user_id"],
            )
            self.assertEqual(len(users), 6, "a header and the five users")
            self.assertIn(ADMIN[0], users[1])

    def test_export_sheets_are_the_tables(self):
        import pyexcel

        client = self.client(ADMIN)
        sheets = {
            url: sorted(pyexcel.get_book(file_type="xlsx", file_content=client.get(url).data).sheet_names())
            for url in self.EXPORTS
        }
        self.assertEqual(
            sheets,
            {
                "/users/export": ["roles", "users"],
                "/uses/export": ["machines", "users", "uses"],
                "/authorizations/export": ["authorizations", "machines", "users"],
                "/interventions/export": ["interventions", "machines", "users"],
            },
        )
        uses = pyexcel.get_book(file_type="xlsx", file_content=client.get("/uses/export").data)["uses"]
        self.assertEqual(len(list(uses.rows())), 3, "a header and the two uses")

    def test_private_pages_are_not_cached(self):
        client = self.client(ADMIN)
        for url in ["/users", "/settings", "/users/export", "/about"]:
            self.assertEqual(client.get(url).headers.get("Cache-Control"), "no-store", url)
        self.assertNotEqual(client.get("/static/css/custom.css").headers.get("Cache-Control"), "no-store")
        self.assertIsNone(self.client().get("/about").headers.get("Cache-Control"))


class TestAccountIntegrity(WebTestCase):
    """One user per email and per card, and an administrator cannot lock itself out (audit M6)."""

    MEMBER = {"name": "New", "surname": "Member", "email": "", "role_id": "3", "card_UUID": ""}
    ADA = {"user_id": 1, "name": "Ada", "surname": "Admin", "email": ADMIN[0], "role_id": "1", "card_UUID": "aaaaaaaa"}

    def count(self, **criteria):
        with self.db.getSession() as session:
            return session.query(User).filter_by(**criteria).count()

    def test_email_is_unique(self):
        client = self.client(ADMIN)
        for email in [ADMIN[0], ADMIN[0].upper(), f" {ADMIN[0]} "]:
            response = client.post("/users/create", data={**self.MEMBER, "name": "Twin", "email": email},
                                   follow_redirects=True)
            self.assertIn(b"alert-danger", response.data, email)
        self.assertEqual(self.count(name="Twin"), 0)

        # An existing user cannot take the address of another one
        client.post("/users/update", data={**self.MEMBER, "user_id": 2, "name": "Stan", "email": ADMIN[0]})
        with self.db.getSession() as session:
            self.assertEqual(session.get(User, 2).email, STAFF[0])
        self.client(ADMIN)  # still logs in the administrator

    def test_email_rules_do_not_block_normal_edits(self):
        client = self.client(ADMIN)
        # Several users without email
        for name in ["NoMail1", "NoMail2"]:
            client.post("/users/create", data={**self.MEMBER, "name": name})
        self.assertEqual(self.count(email=""), 2)
        # The address of a deleted user is free
        client.post("/users/create", data={**self.MEMBER, "name": "Back", "email": "gone@test.org"})
        self.assertEqual(self.count(name="Back", email="gone@test.org"), 1)
        # A user keeps its own address, also when the case changes
        client.post("/users/update", data={**self.ADA, "name": "Ada2", "email": ADMIN[0].upper()})
        self.assertEqual(self.count(name="Ada2", email=ADMIN[0].upper()), 1)
        client.post("/users/update", data=self.ADA)
        # Users who shared an address before this rule can still be edited
        with self.db.getSession() as session:
            session.add_all([
                User(user_id=80, name="Parent", surname="S", role_id=3, email="family@test.org"),
                User(user_id=81, name="Child", surname="S", role_id=3, email="family@test.org"),
            ])
            session.commit()
        client.post("/users/update", data={**self.MEMBER, "user_id": 81, "name": "Kid", "email": "family@test.org"})
        self.assertEqual(self.count(name="Kid"), 1)

    def test_card_is_unique_whatever_the_case(self):
        client = self.client(ADMIN)
        client.post("/users/create", data={**self.MEMBER, "name": "Clone", "card_UUID": "AAAAAAAA"})
        self.assertEqual(self.count(name="Clone"), 0)
        client.post("/users/update", data={**self.MEMBER, "user_id": 2, "name": "Stan", "card_UUID": "AAAAaaaa"})
        with self.db.getSession() as session:
            self.assertIsNone(session.get(User, 2).card_UUID)
        # A user can retype its own card in another case
        client.post("/users/update", data={**self.ADA, "card_UUID": "AAAAAAAA"})
        self.assertEqual(self.count(card_UUID="AAAAAAAA"), 1)
        client.post("/users/update", data=self.ADA)

    def test_board_finds_the_card_whatever_the_case(self):
        with self.db.getSession() as session:
            session.add(User(user_id=90, name="Upper", surname="Case", role_id=2, card_UUID="0BADF00D"))
            session.commit()
        logic = MachineLogic(1)
        for uid, name in [("0badf00d", "Upper"), ("0BADF00D", "Upper"), ("AAAAAAAA", "Ada"), ("aaaaaaaa", "Ada")]:
            answer = json.loads(logic.isAuthorized(uid).serialize())
            self.assertEqual((answer["is_valid"], answer["name"]), (True, name), uid)
        for uid in ["ffffffff", "", None, 12345678, ["aaaaaaaa"], {"uid": "aaaaaaaa"}]:
            answer = json.loads(logic.isAuthorized(uid).serialize())
            self.assertFalse(answer["is_valid"], uid)

    def test_administrator_cannot_lock_itself_out(self):
        client = self.client(ADMIN)
        for case, change in [("disable", {"disabled": "on"}), ("demote", {"role_id": "3"}), ("no role", {"role_id": ""})]:
            response = client.post("/users/update", data={**self.ADA, **change}, follow_redirects=True)
            self.assertIn(b"alert-danger", response.data, case)
        response = client.post("/users/delete/1", follow_redirects=True)
        self.assertIn(b"alert-danger", response.data)
        with self.db.getSession() as session:
            ada = session.get(User, 1)
            self.assertEqual((ada.role_id, ada.disabled, ada.deleted, ada.card_UUID), (1, False, False, "aaaaaaaa"))
        self.assertEqual(client.get("/users").status_code, 200)

        # Its other details can be changed, and other administrators can be demoted, disabled and deleted
        client.post("/users/update", data={**self.ADA, "surname": "Lovelace"})
        self.assertEqual(self.count(surname="Lovelace"), 1)
        other = {"user_id": 5, "name": "Leaving", "surname": "Admin", "email": "leaving@test.org", "card_UUID": ""}
        client.post("/users/update", data={**other, "role_id": "3", "disabled": "on"})
        client.post("/users/delete/5")
        with self.db.getSession() as session:
            leaving = session.get(User, 5)
            self.assertEqual((leaving.role_id, leaving.disabled, leaving.deleted), (3, True, True))

    def test_administrator_cannot_demote_its_own_role(self):
        with self.db.getSession() as session:
            session.add(Role(role_id=4, role_name="managers", backend_admin=True))
            session.commit()
            manager = User(user_id=70, name="Mana", surname="Ger", role_id=4, email="manager@test.org")
            manager.set_password("pw")
            session.add(manager)
            session.commit()
        client = self.client(("manager@test.org", "pw"))
        response = client.post("/roles/edit/4", data={"role_name": "managers"}, follow_redirects=True)
        self.assertIn(b"alert-danger", response.data)
        self.assertEqual(client.get("/roles").status_code, 200)

        # The role can be changed otherwise, and other roles can lose the administration
        client.post("/roles/edit/4", data={"role_name": "bosses", "backend_admin": "on", "maintenance": "on"})
        with self.db.getSession() as session:
            role = session.get(Role, 4)
            self.assertEqual((role.role_name, role.backend_admin, role.maintenance), ("bosses", True, True))
            session.add(Role(role_id=5, role_name="helpers", backend_admin=True))
            session.commit()
        client.post("/roles/edit/5", data={"role_name": "helpers"})
        with self.db.getSession() as session:
            self.assertFalse(session.get(Role, 5).backend_admin)


class TestCsrf(WebTestCase):
    """A form posted by another site is refused: it cannot hold the token of the session (audit H4)."""

    TOKEN = re.compile(rb'name="csrf_token" value="([^"]+)"')
    POST_FORM = re.compile(rb"""<form\b[^>]*method\s*=\s*["']post["'][^>]*>(.*?)</form>""", re.IGNORECASE | re.DOTALL)

    def setUp(self):
        app.config["CSRF_ENABLED"] = True
        self.addCleanup(app.config.__setitem__, "CSRF_ENABLED", False)

    def login(self, credentials=ADMIN):
        """Log in like a browser: load the form, post it with its token."""
        client = app.test_client()
        token = self.TOKEN.search(client.get("/login").data).group(1).decode()
        response = client.post(
            "/login", data={"email": credentials[0], "password": credentials[1], "csrf_token": token}
        )
        self.assertTrue(response.headers["Location"].endswith("/about"))
        return client, token

    def test_every_post_form_holds_the_token(self):
        client, token = self.login()
        with self.db.getSession() as session:
            session.add(Intervention(intervention_id=1, maintenance_id=1, machine_id=1, user_id=1, timestamp=time()))
            session.commit()
        with self.db.getSession() as session:
            reset = session.get(User, 5).get_reset_token(app.config["SECRET_KEY"], b"fablab-bg")
        pages = LIST_PAGES + FORM_PAGES + [
            "/login",
            "/forgot_password",
            f"/reset_token/{reset}",
            "/users/reset/1",
            "/authorizations/edit/1",
            "/authorizations/delete/1",
            "/interventions/edit/1",
            "/interventions/delete/1",
            "/maintenances/delete/1",
            "/machinetypes/delete/1",
            "/roles/delete/2",
            "/system",
        ]
        client.post("/authorizations/create", data={"user_id": 2, "machine_id": 1, "csrf_token": token})
        forms = 0
        pypi = SimpleNamespace(json=lambda: {"info": {"version": "9.9.9"}})
        with patch("FabOMatic.web.routes_system.requests.get", return_value=pypi):
            for url in pages:
                response = client.get(url)
                self.assertEqual(response.status_code, 200, url)
                for form in self.POST_FORM.findall(response.data):
                    forms += 1
                    self.assertIn(b'name="csrf_token" value="' + token.encode() + b'"', form, url)
        self.assertGreater(forms, 30, "the forms of the application were checked")

    def test_no_template_has_a_post_form_without_token(self):
        # Some forms are only rendered in a given state (board to configure, machine online): check the sources
        import glob
        import os

        templates = glob.glob(os.path.join(webapplication.FLASK_TEMPLATES_FOLDER, "*.html"))
        self.assertGreater(len(templates), 40)
        total = 0
        for path in templates:
            with open(path, "rb") as template:
                forms = self.POST_FORM.findall(template.read())
            total += len(forms)
            for form in forms:
                self.assertIn(b'name="csrf_token" value="{{ csrf_token() }}"', form, path)
        self.assertGreaterEqual(total, 37)

    def test_post_without_token_is_refused(self):
        client, token = self.login()
        machine = {"machine_name": "CSRF", "machine_type_id": 1, "machine_hours": 0}

        for case, extra, headers in [
            ("no token", {}, {}),
            ("wrong token", {"csrf_token": "x" * len(token)}, {}),
            ("empty token", {"csrf_token": ""}, {}),
            ("non-ASCII token", {"csrf_token": "é"}, {}),
            ("wrong header", {}, {"X-CSRF-Token": "nope"}),
        ]:
            response = client.post("/machines/create", data={**machine, **extra}, headers=headers)
            self.assertEqual(response.status_code, 400, case)
        with self.db.getSession() as session:
            self.assertEqual(session.query(Machine).filter_by(machine_name="CSRF").count(), 0)

        self.assertEqual(client.post("/machines/create", data={**machine, "csrf_token": token}).status_code, 302)
        machine["machine_name"] = "CSRF by header"
        self.assertEqual(client.post("/machines/create", data=machine, headers={"X-CSRF-Token": token}).status_code, 302)
        with self.db.getSession() as session:
            self.assertEqual(session.query(Machine).filter(Machine.machine_name.like("CSRF%")).count(), 2)

    def test_token_of_another_session_is_refused(self):
        _, token_of_attacker = self.login(STAFF)
        client, _ = self.login()
        response = client.post("/users/delete/5", data={"csrf_token": token_of_attacker})
        self.assertEqual(response.status_code, 400)
        with self.db.getSession() as session:
            self.assertFalse(session.get(User, 5).deleted)

    def test_login_and_uploads_need_the_token(self):
        self.assertEqual(
            app.test_client().post("/login", data={"email": ADMIN[0], "password": ADMIN[1]}).status_code, 400
        )
        client, token = self.login()
        upload = {"db_file": (io.BytesIO(b"not a database"), "notes.txt")}
        self.assertEqual(client.post("/upload_db", data=upload, content_type="multipart/form-data").status_code, 400)
        upload = {"db_file": (io.BytesIO(b"not a database"), "notes.txt"), "csrf_token": token}
        self.assertEqual(client.post("/upload_db", data=upload, content_type="multipart/form-data").status_code, 302)

    def test_reading_pages_needs_no_token(self):
        client, _ = self.login()
        for url in ["/users", "/boards/ota/status", "/language/it", "/about"]:
            self.assertLess(client.get(url).status_code, 400, url)

    def test_session_cookie_is_not_sent_across_sites(self):
        cookie = app.test_client().get("/login").headers["Set-Cookie"]
        for flag in ["Secure", "HttpOnly", "SameSite=Lax"]:
            self.assertIn(flag, cookie)


class TestPasswordReset(WebTestCase):
    """Password reset by email (audit H2)."""

    KEY = property(lambda self: app.config["SECRET_KEY"])

    def request_reset(self, email, **kwargs):
        """Ask for a password reset and return the body of the email which was sent, None if none was."""
        from FabOMatic.web import authentication

        sent = []

        class Now:  # runs the mail thread in the caller
            def __init__(self, target, args):
                self.start = lambda: target(*args)

        with patch.object(authentication, "Thread", Now), patch.object(authentication.mail, "send", sent.append):
            self.client().post("/forgot_password", data={"email": email}, **kwargs)
        return sent[0].body if sent else None

    def token_of(self, body):
        return body.split("/reset_token/")[1].split()[0]

    def test_link_does_not_follow_the_host_header(self):
        import socket

        body = self.request_reset(ADMIN[0], headers={"Host": "evil.example"})
        self.assertNotIn("evil.example", body)
        self.assertIn(f"https://{socket.gethostname()}:23336/reset_token/", body)

    def test_link_uses_the_configured_address(self):
        settings = FabConfig.loadSettings()
        for configured, expected in [
            ("fab.example", "https://fab.example"),
            ("fab.example:8443/", "https://fab.example:8443"),
            ("http://10.0.0.5:23336", "http://10.0.0.5:23336"),
        ]:
            settings["web"]["base_url"] = configured
            with patch.object(FabConfig, "loadSettings", return_value=settings):
                self.assertEqual(FabConfig.getBaseUrl(), expected)
                self.assertIn(f"{expected}/reset_token/", self.request_reset(ADMIN[0]))
        # The value of the example settings is not an address
        settings["web"]["base_url"] = "your.external.url.for.fabomatic"
        with patch.object(FabConfig, "loadSettings", return_value=settings):
            self.assertNotIn("your.external.url", FabConfig.getBaseUrl())

    def test_emailed_link_sets_the_password_once(self):
        token = self.token_of(self.request_reset("nopass@test.org"))
        client = self.client()
        self.assertEqual(client.get(f"/reset_token/{token}").status_code, 200)

        response = client.post(f"/reset_token/{token}", data={"password": "a new password"})
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.client(("nopass@test.org", "a new password"))

        # The same link does not work a second time
        for response in [
            client.get(f"/reset_token/{token}"),
            client.post(f"/reset_token/{token}", data={"password": "password of a thief"}),
        ]:
            self.assertTrue(response.headers["Location"].endswith("/forgot_password"))
        self.client(("nopass@test.org", "a new password"))

    def test_short_password_is_refused(self):
        with self.db.getSession() as session:
            user = session.get(User, 5)
            token = user.get_reset_token(self.KEY, b"fablab-bg")
        response = self.client().post(f"/reset_token/{token}", data={"password": "1234567"})
        self.assertIn(f"/reset_token/{token}", response.headers["Location"])
        self.client(("leaving@test.org", "pw"))  # password unchanged
        self.assertIn(b'minlength="8"', self.client().get(f"/reset_token/{token}").data)

    def test_forged_or_foreign_tokens_are_refused(self):
        from itsdangerous import URLSafeTimedSerializer

        with self.db.getSession() as session:
            admin, other = session.get(User, 1), session.get(User, 5)
            foreign = other.get_reset_token(self.KEY, b"fablab-bg")
            self.assertFalse(admin.accepts_reset_token(foreign, self.KEY, b"fablab-bg"))
            self.assertTrue(other.accepts_reset_token(foreign, self.KEY, b"fablab-bg"))
            self.assertFalse(other.accepts_reset_token(foreign, "another key", b"fablab-bg"))
        tokens = {
            "format before 1.1.4, not bound to the password": URLSafeTimedSerializer(
                secret_key=self.KEY, salt=b"fablab-bg"
            ).dumps({"user_id": 1}),
            "key of the example settings": URLSafeTimedSerializer(
                secret_key="ç°32è+3242039ikòlòà", salt=b"fablab-bg"
            ).dumps({"user_id": 1}),
            "deleted user": None,
            "garbage": "abc.def.ghi",
        }
        with self.db.getSession() as session:
            tokens["deleted user"] = session.get(User, 3).get_reset_token(self.KEY, b"fablab-bg")
        for case, token in tokens.items():
            response = self.client().post(f"/reset_token/{token}", data={"password": "long enough"})
            self.assertTrue(response.headers.get("Location", "").endswith("/forgot_password"), case)
        self.client(ADMIN)  # password unchanged


class TestKnownBugs(WebTestCase):
    """Defects found in the December 2026 review. Remove the decorator when fixing one."""

    @unittest.expectedFailure
    def test_remote_start_with_unknown_card_fails(self):
        self.assertFalse(MachineLogic(1).remoteStart("deadbeef", None))


if __name__ == "__main__":
    unittest.main()
