""" Configuration TOML functions
"""

import os
from pathlib import Path
import locale
import logging
import re
import secrets
import shutil
import socket
import tomllib

import tomli_w

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE_CONFIG_FILE = os.path.join(MODULE_DIR, "conf", "settings.toml")
EXAMPLE_CONFIG_FILE = os.path.join(MODULE_DIR, "conf", "settings.example.toml")
TEST_SETTINGS_PATH = os.path.join(MODULE_DIR, "..", "..", "tests", "test_settings.toml")

# Secret keys published with the application (settings.example.toml, now and before version 1.1.4).
# Anyone can sign a session cookie or a password reset link with them: they are never used.
SECRET_KEY_PLACEHOLDER = "CHANGE-ME"
INSECURE_SECRET_KEYS = {SECRET_KEY_PLACEHOLDER, "ç°32è+3242039ikòlòà"}

# Port of the web server, and value of web.base_url in the example settings (not an address)
WEB_PORT = 23336
BASE_URL_PLACEHOLDER = "your.external.url.for.fabomatic"

useTestSettings = False
firstRun = True
_volatile_secret_key = None  # Used when a random key could not be saved in the config file
_active_config_file = None  # Cache for the active config file path


def getConfigSearchPaths() -> list:
    """Return list of config file paths in priority order.

    Returns:
        list: List of paths to search for settings.toml, first found wins
    """
    paths = []

    # User-specific config directory (XDG-compliant)
    user_config = os.path.join(os.path.expanduser("~"), ".config", "FabOMatic", "settings.toml")
    paths.append(user_config)

    # System-wide config (requires root)
    if os.name != "nt":  # Not Windows
        paths.append("/etc/FabOMatic/settings.toml")

    # Alternative user location
    paths.append(os.path.join(os.path.expanduser("~"), "FabOMatic", "settings.toml"))

    # Original package location (backward compatibility)
    paths.append(PACKAGE_CONFIG_FILE)

    return paths


def getConfigFilePath() -> str:
    """Find and return the path to the active config file.

    Returns:
        str: Path to the first existing config file, or None if none exist
    """
    global _active_config_file

    # Return cached path if available
    if _active_config_file and os.path.exists(_active_config_file):
        return _active_config_file

    # Search for existing config file
    for path in getConfigSearchPaths():
        if os.path.exists(path):
            _active_config_file = path
            return path

    return None


def getWritableConfigPath() -> str:
    """Get the path where config file should be written.

    Returns:
        str: Path where config should be saved (user directory preferred)
    """
    # Try user config directory first (most portable for pip installs)
    user_config_dir = os.path.join(os.path.expanduser("~"), ".config", "FabOMatic")
    user_config_path = os.path.join(user_config_dir, "settings.toml")

    # Create directory if it doesn't exist
    try:
        os.makedirs(user_config_dir, exist_ok=True)
        # Test if writable
        test_file = os.path.join(user_config_dir, ".test_write")
        with open(test_file, 'w') as f:
            f.write("test")
        os.remove(test_file)
        return user_config_path
    except (OSError, PermissionError):
        logging.warning("Cannot write to user config directory: %s", user_config_dir)

    # Fall back to package location
    return PACKAGE_CONFIG_FILE


def loadTomlFile(path: str) -> dict:
    """Parse a TOML file.

    TOML files are UTF-8, but older versions of this application wrote the settings with the
    platform default encoding: fall back to it rather than refusing to start.
    """
    with open(path, "rb") as f:
        content = f.read()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = content.decode(locale.getpreferredencoding(False), errors="replace")
    return tomllib.loads(text)


def checkConfigFile() -> bool:
    """Check if config file exists, create from example if needed.

    Returns:
        bool: True if config file exists or was created successfully
    """
    global _active_config_file

    if useTestSettings:
        test_file = Path(TEST_SETTINGS_PATH)
        if not test_file.exists():
            logging.error("Missing TEST CONF FILE (%s)- try reinstalling", TEST_SETTINGS_PATH)
            return False
        return True

    # Check if config file already exists
    existing_config = getConfigFilePath()
    if existing_config:
        return True

    # No config found, create from example
    example_conf_file = Path(EXAMPLE_CONFIG_FILE)
    if not example_conf_file.exists():
        logging.error("Missing EXAMPLE CONF FILE (%s)- try reinstalling", EXAMPLE_CONFIG_FILE)
        return False

    # Get writable location and create config
    target_path = getWritableConfigPath()
    target_dir = os.path.dirname(target_path)

    try:
        os.makedirs(target_dir, exist_ok=True)
        shutil.copy(EXAMPLE_CONFIG_FILE, target_path)
        _active_config_file = target_path
        # Every installation gets its own secret key: the one of the example file is public
        _writeSecretKey(target_path, secrets.token_urlsafe(32))
        logging.warning("Created default config file at: %s", target_path)
        return True
    except (OSError, PermissionError) as e:
        logging.error("Failed to create config file at %s: %s", target_path, e)
        return False


def loadSettings() -> dict:
    """Load settings from config file.

    Returns:
        dict: Configuration dictionary loaded from TOML file
    """
    global firstRun

    checkConfigFile()

    if useTestSettings:
        if firstRun:
            logging.info("Using TEST settings file: %s", TEST_SETTINGS_PATH)
            firstRun = False
        return loadTomlFile(TEST_SETTINGS_PATH)

    config_path = getConfigFilePath()
    if not config_path:
        raise FileNotFoundError("No configuration file found. Check installation.")

    if firstRun:
        logging.info("Using settings file: %s", config_path)
        firstRun = False

    return loadTomlFile(config_path)


def loadSubSettings(section: str) -> dict:
    conf = loadSettings()
    return conf[section]


def getSetting(section: str, setting: str) -> str:
    """Return setting from settings.toml.

    Args:
        setting (str): Setting to return
        section (str): Section of setting
        settings_path (str, optional): Path to settings.toml. Defaults to CONFIG_FILE.
    """
    settings = loadSettings()
    return settings[section][setting]


def getBaseUrl() -> str:
    """Return the address of the web application for the links sent by email, e.g. https://fabpi.local:23336

    It comes from the settings (web.base_url), by default from the name of this host. It never comes from
    the request being served: its Host header is chosen by whoever sends the request.
    """
    base_url = loadSettings().get("web", {}).get("base_url", "")
    base_url = base_url.strip().rstrip("/") if isinstance(base_url, str) else ""
    if not base_url or base_url == BASE_URL_PLACEHOLDER:
        base_url = f"{socket.gethostname()}:{WEB_PORT}"
    if "://" not in base_url:
        base_url = "https://" + base_url
    return base_url


def isInsecureSecretKey(key) -> bool:
    """Tell if a secret key is missing, empty or one of the keys published with the application."""
    return not isinstance(key, str) or not key.strip() or key in INSECURE_SECRET_KEYS


def _writeSecretKey(path: str, key: str) -> None:
    """Set the secret key in a config file. The rest of the file, comments included, is kept."""
    with open(path, "rb") as f:
        content = f.read()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = content.decode(locale.getpreferredencoding(False), errors="replace")

    # The key is made of URL-safe characters: it needs no escaping in a TOML string
    pattern = r"""^([ \t]*secret_key[ \t]*=[ \t]*)("[^"\n]*"|'[^'\n]*')"""
    text, replaced = re.subn(pattern, rf'\g<1>"{key}"', text, count=1, flags=re.MULTILINE)
    if replaced:
        new_content = text.encode("utf-8")
    else:
        settings = tomllib.loads(text)
        settings.setdefault("web", {})["secret_key"] = key
        new_content = tomli_w.dumps(settings).encode("utf-8")

    # Written aside then moved: the config file is never left half written
    temp_path = path + ".tmp"
    with open(temp_path, "wb") as f:
        f.write(new_content)
    os.replace(temp_path, path)


def getSecretKey() -> str:
    """Return the key which signs the session cookies and the password reset links.

    A key published with the application (or no key) is replaced by a random one, saved in the config
    file. Open sessions and pending password reset links are lost when this happens.
    """
    global _volatile_secret_key

    key = loadSettings().get("web", {}).get("secret_key")
    if not isInsecureSecretKey(key):
        return key

    if _volatile_secret_key is not None:
        return _volatile_secret_key

    new_key = secrets.token_urlsafe(32)
    config_path = None if useTestSettings else getConfigFilePath()
    if config_path:
        try:
            _writeSecretKey(config_path, new_key)
            logging.warning(
                "The secret key of %s was missing or the published example key: replaced by a random key. "
                "Users must log in again.",
                config_path,
            )
            return new_key
        except (OSError, ValueError) as e:
            logging.error("Could not save a new secret key in %s: %s", config_path, e)

    logging.error(
        "No safe secret key in the settings: using a temporary key, users must log in again after every restart. "
        "Set web.secret_key to a random string."
    )
    _volatile_secret_key = new_key
    return new_key


def validateSettings(settings: dict) -> tuple[bool, str]:
    """Validate settings before saving.

    Args:
        settings (dict): Configuration dictionary to validate

    Returns:
        tuple[bool, str]: (is_valid, error_message)
    """
    required_sections = ["database", "MQTT", "web", "email"]
    required_fields = {
        "database": ["url", "name"],
        "MQTT": ["broker", "port", "client_id", "topic", "reply_subtopic", "stats_topic"],
        "web": ["secret_key", "default_admin_email"],
        "email": ["server", "port", "use_tls", "username", "password", "sender"]
    }

    # Check required sections exist
    for section in required_sections:
        if section not in settings:
            return False, f"Missing required section: {section}"

        # Check required fields in each section
        for field in required_fields[section]:
            if field not in settings[section]:
                return False, f"Missing required field: {section}.{field}"

    # Validate specific field types and values
    try:
        # MQTT port must be valid
        mqtt_port = settings["MQTT"]["port"]
        if not isinstance(mqtt_port, int) or mqtt_port < 1 or mqtt_port > 65535:
            return False, "MQTT port must be between 1 and 65535"

        # Email port must be valid
        email_port = settings["email"]["port"]
        if not isinstance(email_port, int) or email_port < 1 or email_port > 65535:
            return False, "Email port must be between 1 and 65535"

        # The OTA section is optional
        ota_port = settings.get("ota", {}).get("port", 3232)
        if not isinstance(ota_port, int) or ota_port < 1 or ota_port > 65535:
            return False, "OTA port must be between 1 and 65535"

        # use_tls must be boolean
        if not isinstance(settings["email"]["use_tls"], bool):
            return False, "Email use_tls must be true or false"

        # Database URL must not be empty
        if not settings["database"]["url"].strip():
            return False, "Database URL cannot be empty"

        # Secret key must not be empty
        if not settings["web"]["secret_key"].strip():
            return False, "Web secret key cannot be empty"

        if isInsecureSecretKey(settings["web"]["secret_key"]):
            return False, "Web secret key is the example key: choose a random string"

    except (KeyError, TypeError, ValueError) as e:
        return False, f"Validation error: {str(e)}"

    return True, ""


def saveSettings(settings: dict) -> tuple[bool, str]:
    """Save settings to config file.

    Args:
        settings (dict): Configuration dictionary to save

    Returns:
        tuple[bool, str]: (success, error_message)
    """
    if useTestSettings:
        logging.warning("Cannot save settings in test mode")
        return False, "Cannot save settings in test mode"

    # Validate settings first
    is_valid, error_msg = validateSettings(settings)
    if not is_valid:
        logging.error("Settings validation failed: %s", error_msg)
        return False, error_msg

    config_path = getConfigFilePath()
    if not config_path:
        # No existing config, use writable path
        config_path = getWritableConfigPath()

    try:
        # Create backup of existing config
        if os.path.exists(config_path):
            backup_path = config_path + ".bak"
            shutil.copy(config_path, backup_path)
            logging.info("Created backup at: %s", backup_path)

        # Write new config
        with open(config_path, "wb") as f:
            tomli_w.dump(settings, f)

        logging.info("Settings saved to: %s", config_path)
        return True, ""

    except (OSError, PermissionError, IOError, TypeError, ValueError) as e:
        error_msg = f"Failed to save settings: {str(e)}"
        logging.error("Failed to save settings to %s: %s", config_path, e)
        return False, error_msg


def getDatabaseUrl() -> str:
    # Get the database URL
    db_url = getSetting("database", "url")

    # Check if it's a SQLite URL
    if db_url.startswith("sqlite:///"):
        # Remove the prefix to get the file path
        file_path = db_url[len("sqlite:///") :]

        # Get the absolute path
        absolute_path = os.path.abspath(file_path)

        # Add the prefix back to get the absolute URL
        absolute_url = "sqlite:///" + absolute_path
    else:
        # If it's not a SQLite URL, just use it as is
        absolute_url = db_url
    return absolute_url
