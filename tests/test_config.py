"""Test configuration management functionality."""

import os
import tempfile
import shutil
import pytest

from FabOMatic.conf import FabConfig


class TestConfigPaths:
    """Test configuration file path resolution."""

    def test_get_config_search_paths(self):
        """Test that config search paths are returned in correct order."""
        paths = FabConfig.getConfigSearchPaths()

        user_config_suffix = os.path.join(".config", "FabOMatic", "settings.toml")
        home_config_suffix = os.path.join("FabOMatic", "settings.toml")
        package_config_suffix = os.path.join("conf", "settings.toml")

        if os.name == "nt":
            assert len(paths) == 3, "Should return 3 search paths on Windows (no /etc)"
            assert paths[0].endswith(user_config_suffix), "First should be user config"
            assert paths[1].endswith(home_config_suffix), "Second should be home directory"
            assert paths[2].endswith(package_config_suffix), "Third should be package directory"
        else:
            assert len(paths) == 4, "Should return 4 search paths"
            assert paths[0].endswith(user_config_suffix), "First should be user config"
            assert paths[1] == "/etc/FabOMatic/settings.toml", "Second should be system config"
            assert paths[2].endswith(home_config_suffix), "Third should be home directory"
            assert package_config_suffix in paths[3], "Fourth should be package directory"

    def test_get_writable_config_path(self):
        """Test that writable config path is determined correctly."""
        writable_path = FabConfig.getWritableConfigPath()

        assert writable_path is not None, "Should return a writable path"
        # Should prefer user config directory
        user_config_suffix = os.path.join(".config", "FabOMatic")
        package_config_suffix = os.path.join("conf", "settings.toml")
        assert user_config_suffix in writable_path or package_config_suffix in writable_path


class TestConfigValidation:
    """Test configuration validation."""

    def test_validate_complete_settings(self):
        """Test validation of complete valid settings."""
        valid_settings = {
            "database": {
                "url": "sqlite:///test.db",
                "name": "testdb"
            },
            "MQTT": {
                "broker": "localhost",
                "port": 1883,
                "client_id": "test-client",
                "topic": "machine",
                "reply_subtopic": "/reply",
                "stats_topic": "stats"
            },
            "web": {
                "secret_key": "test-secret-key",
                "default_admin_email": "admin@test.com"
            },
            "email": {
                "server": "smtp.test.com",
                "port": 587,
                "use_tls": True,
                "username": "user",
                "password": "pass",
                "sender": "noreply@test.com"
            }
        }

        is_valid, error_msg = FabConfig.validateSettings(valid_settings)
        assert is_valid, f"Valid settings should pass validation: {error_msg}"
        assert error_msg == "", "Error message should be empty for valid settings"

    def test_validate_missing_section(self):
        """Test validation fails when required section is missing."""
        invalid_settings = {
            "database": {"url": "sqlite:///test.db", "name": "testdb"},
            "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                     "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
            "web": {"secret_key": "secret", "default_admin_email": "test@test.com"}
            # Missing "email" section
        }

        is_valid, error_msg = FabConfig.validateSettings(invalid_settings)
        assert not is_valid, "Should fail validation with missing section"
        assert "email" in error_msg.lower(), "Error message should mention missing section"

    def test_validate_missing_field(self):
        """Test validation fails when required field is missing."""
        invalid_settings = {
            "database": {"url": "sqlite:///test.db"},  # Missing "name"
            "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                     "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
            "web": {"secret_key": "secret", "default_admin_email": "test@test.com"},
            "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                     "username": "user", "password": "pass", "sender": "test@test.com"}
        }

        is_valid, error_msg = FabConfig.validateSettings(invalid_settings)
        assert not is_valid, "Should fail validation with missing field"
        assert "name" in error_msg.lower(), "Error message should mention missing field"

    def test_validate_invalid_mqtt_port(self):
        """Test validation fails with invalid MQTT port."""
        invalid_settings = {
            "database": {"url": "sqlite:///test.db", "name": "testdb"},
            "MQTT": {"broker": "localhost", "port": 99999,  # Invalid port
                     "client_id": "test", "topic": "machine",
                     "reply_subtopic": "/reply", "stats_topic": "stats"},
            "web": {"secret_key": "secret", "default_admin_email": "test@test.com"},
            "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                     "username": "user", "password": "pass", "sender": "test@test.com"}
        }

        is_valid, error_msg = FabConfig.validateSettings(invalid_settings)
        assert not is_valid, "Should fail validation with invalid port"
        assert "port" in error_msg.lower(), "Error message should mention port issue"

    def test_validate_empty_database_url(self):
        """Test validation fails with empty database URL."""
        invalid_settings = {
            "database": {"url": "   ", "name": "testdb"},  # Empty URL
            "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                     "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
            "web": {"secret_key": "secret", "default_admin_email": "test@test.com"},
            "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                     "username": "user", "password": "pass", "sender": "test@test.com"}
        }

        is_valid, error_msg = FabConfig.validateSettings(invalid_settings)
        assert not is_valid, "Should fail validation with empty database URL"
        assert "database" in error_msg.lower() or "url" in error_msg.lower()


class TestConfigSaveLoad:
    """Test saving and loading configuration."""

    def test_save_and_load_settings(self):
        """Test saving settings to a temporary file and loading them back."""
        # Create a temporary directory for testing
        with tempfile.TemporaryDirectory() as temp_dir:
            test_config_path = os.path.join(temp_dir, "test_settings.toml")

            test_settings = {
                "database": {"url": "sqlite:///test.db", "name": "testdb"},
                "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                         "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
                "web": {"secret_key": "test-secret", "default_admin_email": "test@test.com"},
                "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                         "username": "testuser", "password": "testpass", "sender": "noreply@test.com"}
            }

            # Save directly using tomli_w for initial setup
            import tomli_w
            with open(test_config_path, 'wb') as f:
                tomli_w.dump(test_settings, f)

            # Temporarily disable test mode to test actual load/save functionality
            original_test_mode = FabConfig.useTestSettings
            original_cache = FabConfig._active_config_file
            FabConfig.useTestSettings = False
            FabConfig._active_config_file = test_config_path

            try:
                # Load settings to verify
                loaded_settings = FabConfig.loadSettings()
                assert loaded_settings["database"]["url"] == "sqlite:///test.db"
                assert loaded_settings["MQTT"]["port"] == 1883
                assert loaded_settings["web"]["secret_key"] == "test-secret"
                assert loaded_settings["email"]["use_tls"] is True

                # Modify and save through FabConfig
                loaded_settings["database"]["url"] = "sqlite:///modified.db"
                success, error_msg = FabConfig.saveSettings(loaded_settings)
                assert success, f"Should save settings successfully: {error_msg}"

                # Load again to verify modification
                FabConfig._active_config_file = test_config_path  # Reset cache
                modified_settings = FabConfig.loadSettings()
                assert modified_settings["database"]["url"] == "sqlite:///modified.db"
            finally:
                # Restore original state
                FabConfig.useTestSettings = original_test_mode
                FabConfig._active_config_file = original_cache

    def test_save_creates_backup(self):
        """Test that saving creates a backup of existing config."""
        with tempfile.TemporaryDirectory() as temp_dir:
            test_config_path = os.path.join(temp_dir, "test_settings.toml")
            backup_path = test_config_path + ".bak"

            initial_settings = {
                "database": {"url": "sqlite:///initial.db", "name": "initial"},
                "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                         "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
                "web": {"secret_key": "initial-secret", "default_admin_email": "initial@test.com"},
                "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                         "username": "user", "password": "pass", "sender": "noreply@test.com"}
            }

            # Create initial config file
            import tomli_w
            with open(test_config_path, 'wb') as f:
                tomli_w.dump(initial_settings, f)

            # Temporarily disable test mode to test actual save functionality
            original_test_mode = FabConfig.useTestSettings
            original_cache = FabConfig._active_config_file
            FabConfig.useTestSettings = False
            FabConfig._active_config_file = test_config_path

            try:
                # Update settings
                updated_settings = initial_settings.copy()
                updated_settings["database"]["url"] = "sqlite:///updated.db"

                # Save updated settings (should create backup)
                success, _ = FabConfig.saveSettings(updated_settings)
                assert success, "Should save successfully"
                assert os.path.exists(backup_path), "Backup file should be created"

                # Verify backup contains original content
                backup_content = FabConfig.loadTomlFile(backup_path)
                assert backup_content["database"]["url"] == "sqlite:///initial.db"

                # Verify current file has updated content
                current_content = FabConfig.loadTomlFile(test_config_path)
                assert current_content["database"]["url"] == "sqlite:///updated.db"
            finally:
                # Restore original state
                FabConfig.useTestSettings = original_test_mode
                FabConfig._active_config_file = original_cache

    def test_save_fails_with_invalid_settings(self):
        """Test that saving fails when settings are invalid."""
        invalid_settings = {
            "database": {"url": "sqlite:///test.db"},  # Missing "name"
            "MQTT": {"broker": "localhost", "port": 1883, "client_id": "test",
                     "topic": "machine", "reply_subtopic": "/reply", "stats_topic": "stats"},
            "web": {"secret_key": "secret", "default_admin_email": "test@test.com"},
            "email": {"server": "smtp.test.com", "port": 587, "use_tls": True,
                     "username": "user", "password": "pass", "sender": "test@test.com"}
        }

        success, error_msg = FabConfig.saveSettings(invalid_settings)
        assert not success, "Should fail to save invalid settings"
        assert error_msg != "", "Should provide error message"


class TestSecretKey:
    """The secret key signs sessions and password reset links: the published example key is never used."""

    @pytest.fixture
    def real_settings(self, tmp_path, monkeypatch):
        """Run FabConfig on a config file in a temporary directory instead of the test settings."""
        config_path = str(tmp_path / "settings.toml")
        monkeypatch.setattr(FabConfig, "useTestSettings", False)
        monkeypatch.setattr(FabConfig, "_active_config_file", None)
        monkeypatch.setattr(FabConfig, "_volatile_secret_key", None)
        monkeypatch.setattr(FabConfig, "getConfigSearchPaths", lambda: [config_path])
        monkeypatch.setattr(FabConfig, "getWritableConfigPath", lambda: config_path)
        return config_path

    def test_example_key_is_insecure(self):
        example = FabConfig.loadTomlFile(FabConfig.EXAMPLE_CONFIG_FILE)
        assert FabConfig.isInsecureSecretKey(example["web"]["secret_key"])
        assert FabConfig.isInsecureSecretKey("ç°32è+3242039ikòlòà"), "key published before 1.1.4"
        assert FabConfig.isInsecureSecretKey("") and FabConfig.isInsecureSecretKey(None)
        assert not FabConfig.isInsecureSecretKey("a-key-chosen-by-the-administrator")

    def test_new_config_file_gets_a_random_key(self, real_settings):
        assert FabConfig.checkConfigFile()
        created = FabConfig.loadTomlFile(real_settings)
        example = FabConfig.loadTomlFile(FabConfig.EXAMPLE_CONFIG_FILE)

        assert not FabConfig.isInsecureSecretKey(created["web"]["secret_key"])
        assert len(created["web"]["secret_key"]) >= 32
        # Nothing else changes
        created["web"]["secret_key"] = example["web"]["secret_key"]
        assert created == example

    def test_published_key_of_an_existing_installation_is_replaced_once(self, real_settings):
        with open(real_settings, "w", encoding="utf-8") as f:
            f.write('# my settings\n[web]\nsecret_key = "ç°32è+3242039ikòlòà"   # keep me\nbase_url = "fab.example"\n')

        key = FabConfig.getSecretKey()

        assert not FabConfig.isInsecureSecretKey(key)
        assert FabConfig.getSecretKey() == key, "the key is saved: sessions survive a restart"
        with open(real_settings, encoding="utf-8") as f:
            content = f.read()
        assert content.startswith("# my settings\n") and "# keep me" in content, "comments are kept"
        assert FabConfig.loadTomlFile(real_settings)["web"] == {"secret_key": key, "base_url": "fab.example"}

    def test_chosen_key_is_kept(self, real_settings):
        with open(real_settings, "w", encoding="utf-8") as f:
            f.write('[web]\nsecret_key = "a-key-chosen-by-the-administrator"\n')
        assert FabConfig.getSecretKey() == "a-key-chosen-by-the-administrator"

    def test_missing_key_is_added(self, real_settings):
        with open(real_settings, "w", encoding="utf-8") as f:
            f.write('[web]\ndefault_admin_email = "a@b.c"\n')
        key = FabConfig.getSecretKey()
        assert FabConfig.loadTomlFile(real_settings)["web"] == {"default_admin_email": "a@b.c", "secret_key": key}

    def test_read_only_config_falls_back_to_a_temporary_key(self, real_settings, monkeypatch):
        with open(real_settings, "w", encoding="utf-8") as f:
            f.write('[web]\nsecret_key = "CHANGE-ME"\n')

        def refuse(_path, _key):
            raise PermissionError("read-only")

        monkeypatch.setattr(FabConfig, "_writeSecretKey", refuse)
        key = FabConfig.getSecretKey()
        assert not FabConfig.isInsecureSecretKey(key)
        assert FabConfig.getSecretKey() == key, "one key for the life of the process"

    def test_settings_with_the_example_key_are_refused(self):
        settings = FabConfig.loadTomlFile(FabConfig.EXAMPLE_CONFIG_FILE)
        is_valid, error_msg = FabConfig.validateSettings(settings)
        assert not is_valid and "secret key" in error_msg
        settings["web"]["secret_key"] = "a-key-chosen-by-the-administrator"
        assert FabConfig.validateSettings(settings) == (True, "")
