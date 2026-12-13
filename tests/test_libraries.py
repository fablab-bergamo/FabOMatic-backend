""" Smoke tests of the third-party libraries, to catch regressions when they are upgraded. """

# pylint: disable=missing-function-docstring,missing-class-docstring,missing-module-docstring

import os
import tempfile
import unittest
from time import sleep, time

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from tests.common import get_simple_db  # must come first: switches FabConfig to the test settings
from FabOMatic.conf import FabConfig
from FabOMatic.database.models import Authorization, Machine, Use, User
from FabOMatic.mqtt.MQTTInterface import MQTTInterface
from FabOMatic.mqtt.mqtt_types import MachineQuery


class TestToml(unittest.TestCase):
    """tomllib (reading) and tomli-w (writing) replaced the toml package."""

    def test_example_settings_are_valid(self):
        settings = FabConfig.loadTomlFile(FabConfig.EXAMPLE_CONFIG_FILE)
        # Only the secret key of the example is refused: an installation gets its own (see TestSecretKey)
        settings["web"]["secret_key"] = "a-key-chosen-by-the-administrator"
        self.assertEqual(FabConfig.validateSettings(settings), (True, ""))

    def test_round_trip_keeps_types_and_accents(self):
        settings = FabConfig.loadTomlFile(FabConfig.EXAMPLE_CONFIG_FILE)
        settings["web"]["secret_key"] = 'ç°è"òà\\ €'
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "settings.toml")
            original = FabConfig.useTestSettings, FabConfig._active_config_file
            FabConfig.useTestSettings, FabConfig._active_config_file = False, path
            try:
                open(path, "w").close()
                self.assertEqual(FabConfig.saveSettings(settings), (True, ""))
                self.assertEqual(FabConfig.loadSettings(), settings)
                self.assertIsInstance(FabConfig.getSetting("MQTT", "port"), int)
                self.assertIs(FabConfig.getSetting("email", "use_tls"), True)
            finally:
                FabConfig.useTestSettings, FabConfig._active_config_file = original

    def test_legacy_non_utf8_file_is_still_read(self):
        # The toml package wrote files with the platform encoding
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "settings.toml")
            with open(path, "wb") as f:
                f.write('[web]\nsecret_key = "caffè"\n'.encode("cp1252"))
            self.assertIn("caff", FabConfig.loadTomlFile(path)["web"]["secret_key"])


class TestPahoMqtt(unittest.TestCase):
    """paho-mqtt 2.x with callback API version 2."""

    def test_publish_and_receive(self):
        received = []
        mqtt = MQTTInterface()
        mqtt.setMessageCallback(lambda machine, query: received.append((machine, query)))
        mqtt.connect()
        try:
            deadline = time() + 5
            while not mqtt.connected and time() < deadline:
                sleep(0.1)
            self.assertTrue(mqtt.connected, "on_connect callback was not called")

            self.assertTrue(mqtt._publish("machine/42", MachineQuery().serialize()))
            while not received and time() < deadline:
                sleep(0.1)
            self.assertEqual([(m, type(q)) for m, q in received], [(42, MachineQuery)])
        finally:
            mqtt.disconnect()

    def test_refused_connection_is_not_connected(self):
        from paho.mqtt.packettypes import PacketTypes
        from paho.mqtt.reasoncodes import ReasonCode

        mqtt = MQTTInterface()
        mqtt._onConnect(None, None, None, ReasonCode(PacketTypes.CONNACK, "Not authorized"))
        self.assertFalse(mqtt.connected)
        mqtt._onConnect(None, None, None, ReasonCode(PacketTypes.CONNACK, "Success"))
        self.assertTrue(mqtt.connected)


class TestSqlAlchemyAndAlembic(unittest.TestCase):
    def test_orm_basics(self):
        db = get_simple_db()
        with db.getSession() as session:
            machine = session.query(Machine).first()
            user = session.query(User).first()
            self.assertIs(session.get(Machine, machine.machine_id), machine)

            now = time()
            session.add_all(
                [Use(user_id=user.user_id, machine_id=machine.machine_id, start_timestamp=now - d, last_seen=now,
                     end_timestamp=now) for d in (60, 120)]
            )
            session.commit()
            total = session.query(func.sum(Use.end_timestamp - Use.start_timestamp)).filter(
                Use.machine_id == machine.machine_id, Use.start_timestamp >= now - 120).scalar()
            self.assertAlmostEqual(total, 180, places=3)

            # Foreign keys are enforced through the PRAGMA set by the connect event listener
            session.add(Authorization(user_id=user.user_id, machine_id=99999))
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_fresh_database_is_at_the_single_migration_head(self):
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        from FabOMatic.database.DatabaseBackend import MIGRATIONS_DIR

        db = get_simple_db()
        heads = ScriptDirectory(MIGRATIONS_DIR).get_heads()
        self.assertEqual(len(heads), 1, "Migrations must have a single head")
        with db._engine.connect() as connection:
            self.assertEqual(MigrationContext.configure(connection).get_current_revision(), heads[0])


class TestWebStack(unittest.TestCase):
    def test_adhoc_https_certificate(self):
        # The server starts with ssl_context="adhoc", which needs cryptography (installed with pyOpenSSL)
        import ssl

        import OpenSSL
        from werkzeug.serving import generate_adhoc_ssl_context

        self.assertIsInstance(generate_adhoc_ssl_context(), ssl.SSLContext)
        self.assertTrue(OpenSSL.SSL.OpenSSL_version(OpenSSL.SSL.OPENSSL_VERSION))

    def test_bootstrap_assets_are_served(self):
        from FabOMatic.web import webapplication

        client = webapplication.app.test_client()
        css = client.get("/static/css/bootstrap.min.css")
        js = client.get("/static/js/bootstrap.bundle.min.js")
        self.assertEqual((css.status_code, js.status_code), (200, 200))
        self.assertIn(b"Bootstrap  v5.3.", css.data[:200])
        self.assertIn(b"Bootstrap v5.3.", js.data[:200])
        self.assertIn(b"navbar-expand-lg", css.data)


if __name__ == "__main__":
    unittest.main()
