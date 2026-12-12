""" Routes for managing roles. """

# pylint: disable=C0116

from flask import flash, redirect, render_template, Response, request, send_file, url_for
from flask_login import login_required
from flask_babel import gettext
from importlib.metadata import version

from FabOMatic.conf import FabConfig
from .authentication import backend_admin_required
from FabOMatic.database.repositories import BoardsRepository, MachineRepository
from .routes_boards import boards_to_configure, online_serials
from FabOMatic.database.DatabaseBackend import DatabaseBackend
from . import webapplication
from .webapplication import DBSession, app
import logging
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import psutil
import subprocess
import requests


@app.route("/system")
@login_required
@backend_admin_required
def system():
    db_file = FabConfig.getDatabaseUrl().replace("sqlite:///", "")
    db_size = os.path.getsize(db_file)
    # Returns information about the host machine (Raspberry Pi)
    machine_info = f"{platform.uname() }, CPU:{os.cpu_count()}"
    total, used, disk_free = shutil.disk_usage(__file__)
    stats = psutil.virtual_memory()
    ram_free = getattr(stats, "available")

    # application details
    app_version = version("FabOMatic")

    # check if there is an updated pypi package
    package = "FabOMatic"  # replace with the package you want to check
    try:
        response = requests.get(f"https://pypi.org/pypi/{package}/json", timeout=5)
        latest_version = response.json()["info"]["version"]
    except Exception as e:  # The backend often runs on a LAN without internet access
        logging.warning("Could not check the latest version on PyPI: %s", e)
        latest_version = None

    # Get the boards from the database repository
    session = DBSession()
    board_repo = BoardsRepository(session)
    boards = board_repo.get_all()

    return render_template(
        "view_system.html",
        db_size=int(db_size / 1024),
        machine_info=machine_info,
        disk_free=int(disk_free / 1024 / 1024),
        ram_free=int(ram_free / 1024 / 1024),
        app_version=app_version,
        latest_version=latest_version,
        db_file=db_file,
        boards=boards,
        to_configure=boards_to_configure(session),
        # Any board which is online can be given another machine, not only the ones to configure
        online_serials=online_serials(),
        machines=MachineRepository(session).get_all(),
    )


@app.route("/download_db")
@login_required
@backend_admin_required
def download_db():
    # Returns of copy of the SQLite database to the user
    db_file = FabConfig.getDatabaseUrl().replace("sqlite:///", "")
    return send_file(db_file, as_attachment=True)


@app.route("/download_logs")
@login_required
@backend_admin_required
def download_logs():
    log_dir = os.path.expanduser("~/log")
    log_file = os.path.join(log_dir, "log.txt")
    return send_file(log_file, as_attachment=True)


# Tables every database of the application has had since its first version
REQUIRED_TABLES = {"users", "roles", "machines", "machine_types"}


def check_database_file(path: str) -> str | None:
    """Tell why a file cannot replace the database of the application. Returns None if it can."""
    try:
        with open(path, "rb") as candidate:
            if candidate.read(16) != b"SQLite format 3\x00":
                return gettext("This file is not a SQLite database.")
        # Read-only: checking a file must not change it
        connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                return gettext("This database file is damaged.")
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not REQUIRED_TABLES <= tables or "alembic_version" not in tables:
                return gettext("This file is not a database of this application.")
            revisions = {row[0] for row in connection.execute("SELECT version_num FROM alembic_version")}
            if not revisions or not revisions <= DatabaseBackend.knownRevisions():
                return gettext("This database comes from a more recent version of the application: update it first.")
            if connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                return gettext("This database has no user: nobody could log in.")
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as e:
        logging.warning("Uploaded database refused: %s", e)
        return gettext("This database file is damaged.")
    return None


@app.route("/upload_db", methods=["POST"])
@login_required
@backend_admin_required
def upload_db():
    page = redirect(url_for("system"))
    if "db_file" not in request.files:
        return page

    new_db_file = request.files["db_file"]
    if not new_db_file.filename.lower().endswith(".sqldb"):
        flash(gettext("File must have sqldb extension"), "error")
        return page

    db_url = FabConfig.getDatabaseUrl()
    if not db_url.startswith("sqlite:///"):
        flash(gettext("Only a SQLite database can be restored from a file."), "error")
        return page
    actual_db_file = db_url.replace("sqlite:///", "")

    # The upload is checked aside: the database in use is only replaced by a database which can be used
    candidate = actual_db_file + ".upload"
    new_db_file.save(candidate)
    problem = check_database_file(candidate)
    if problem:
        os.remove(candidate)
        flash(gettext("Database was not replaced.") + " " + problem, "error")
        return page

    # Backup existing file
    backup_copy = actual_db_file + ".bak"
    shutil.copyfile(actual_db_file, backup_copy)

    # No connection may keep reading the previous file
    database = app.backend.getDatabase() if hasattr(app.backend, "getDatabase") else None
    webapplication.engine.dispose()
    if database is not None:
        database.dispose()
    try:
        os.replace(candidate, actual_db_file)
    except OSError:
        # Windows does not replace a file which is open (a connection opened in the meantime)
        shutil.copyfile(candidate, actual_db_file)
        os.remove(candidate)
    logging.warning("Database replaced by an uploaded file. Previous copy: %s", backup_copy)

    flash(gettext("Database was replaced. Previous copy can be found at ") + backup_copy, "success")
    # A backup made by an older version needs the migrations, which otherwise only run at startup
    try:
        if database is not None:
            database.createAndUpdateDatabase()
    except Exception as e:
        logging.error("Could not update the restored database: %s", e, exc_info=True)
        flash(gettext("Restart the application to finish the restore."), "error")
    return page


@app.route("/update_app", methods=["POST"])
@login_required
@backend_admin_required
def update_app():
    upgrade_output = subprocess.run(
        ["pip", "install", "FabOMatic", "--upgrade"],
        check=True,
        text=True,
        capture_output=True,
    )

    # Restart the application using Systemd
    if platform.system() != "Windows":
        restart_output = subprocess.run(
            ["systemctl", "--user", "restart", "FabOMatic.service"], check=True, text=True, capture_output=True
        )
        restart_output = f"Restart output:\n{restart_output.stdout}"
    else:
        restart_output = "Restart skipped because application is running on Windows or not running under systemd."

    output = f"Upgrade results : PIP output:\n{upgrade_output}\n\nSystemd output:\n{restart_output}"

    return Response(output, mimetype="text/plain")


@app.route("/reboot", methods=["POST"])
@login_required
@backend_admin_required
def reboot():
    if platform.system() != "Windows":
        reboot_output = subprocess.run(["sudo", "reboot"], check=True, text=True, capture_output=True)
        reboot_output = f"Reboot output:\n{reboot_output.stdout}"
    else:
        reboot_output = "Reboot skipped because application is running on Windows"

    return Response(reboot_output, mimetype="text/plain")


@app.route("/restart_app", methods=["POST"])
@login_required
@backend_admin_required
def restart_app():
    # Restart the application using Systemd
    if platform.system() != "Windows":
        restart_output = subprocess.run(
            ["systemctl", "--user", "restart", "FabOMatic.service"], check=True, text=True, capture_output=True
        )
        restart_output = f"Restart output:\n{restart_output.stdout}"
    else:
        restart_output = "Restart skipped because application is running on Windows or not running under systemd."

    return Response(restart_output, mimetype="text/plain")


@app.route("/settings")
@login_required
@backend_admin_required
def view_settings():
    """Display the system configuration editor."""
    settings = FabConfig.loadSettings()
    config_file = FabConfig.getConfigFilePath()
    if not config_file:
        config_file = FabConfig.getWritableConfigPath()
    return render_template("view_settings.html", settings=settings, config_file=config_file)


@app.route("/settings/save", methods=["POST"])
@login_required
@backend_admin_required
def save_settings():
    """Save updated configuration settings."""
    try:
        # Parse form data into nested dictionary structure
        settings = {}
        for key, value in request.form.items():
            # Skip empty password fields
            if key in ("email.password", "ota.password") and value == "":
                continue

            # Parse dotted keys (e.g., "database.url" -> settings["database"]["url"])
            parts = key.split(".")
            if len(parts) == 2:
                section, setting = parts
                if section not in settings:
                    settings[section] = {}

                # Handle boolean checkbox values
                if key in ["email.use_tls", "weekly_summary.enabled"]:
                    settings[section][setting] = True
                # Convert numeric values
                elif setting in ["port"]:
                    settings[section][setting] = int(value)
                else:
                    settings[section][setting] = value

        # Handle unchecked checkboxes (not present in form data)
        if "email.use_tls" not in request.form:
            if "email" not in settings:
                settings["email"] = {}
            settings["email"]["use_tls"] = False

        if "weekly_summary.enabled" not in request.form:
            if "weekly_summary" not in settings:
                settings["weekly_summary"] = {}
            settings["weekly_summary"]["enabled"] = False

        # Load current settings to preserve password if not changed
        current_settings = FabConfig.loadSettings()
        if "email" in settings and "password" not in settings["email"]:
            settings["email"]["password"] = current_settings.get("email", {}).get("password", "")

        # Merge with current settings to preserve any fields not in form
        for section in current_settings:
            if section not in settings:
                settings[section] = current_settings[section]
            else:
                # Merge section-level settings
                for key in current_settings[section]:
                    if key not in settings[section]:
                        settings[section][key] = current_settings[section][key]

        # Save settings
        success, error_msg = FabConfig.saveSettings(settings)
        if success:
            flash(gettext("Settings saved successfully. Please restart the application for changes to take effect."), "success")
        else:
            flash(gettext("Failed to save settings: ") + error_msg, "error")

    except Exception as e:
        flash(gettext("Error saving settings: ") + str(e), "error")

    return redirect(url_for("view_settings"))
