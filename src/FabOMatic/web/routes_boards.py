"""Routes for the firmware update of the boards (OTA)."""

# pylint: disable=C0116

from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required
from flask_babel import gettext
from werkzeug.utils import secure_filename

from FabOMatic.conf import FabConfig
from FabOMatic.database.models import Board, Use
from FabOMatic.database.repositories import BoardsRepository
from FabOMatic.logic.BoardOTA import OTA_DEFAULT_PORT, FirmwareImage, OTATarget, board_build, ota_manager
from .authentication import backend_admin_required
from .webapplication import DBSession, app


def _ota_settings() -> tuple[str, int]:
    """OTA password and port of the boards. The [ota] section of the settings is optional."""
    conf = FabConfig.loadSettings().get("ota", {})
    return conf.get("password", ""), int(conf.get("port", OTA_DEFAULT_PORT))


def _machines_in_use(session) -> set[int]:
    return {use.machine_id for use in session.query(Use).filter(Use.end_timestamp.is_(None))}


def _board_state(board: Board, in_use: set[int]) -> dict:
    online = board.machine.isOnline()
    busy = board.machine_id in in_use
    return {
        "board_id": board.board_id,
        "fw_version": board.fw_version,
        "online": online,
        "in_use": busy,
        "selectable": online and not busy,
    }


@app.route("/boards/ota", methods=["GET"])
@login_required
@backend_admin_required
def boards_ota():
    session = DBSession()
    boards = BoardsRepository(session).get_all()
    in_use = _machines_in_use(session)
    states = {board.board_id: _board_state(board, in_use) for board in boards}
    password, _port = _ota_settings()
    return render_template(
        "view_boards_ota.html",
        boards=boards,
        states=states,
        password_configured=bool(password),
    )


@app.route("/boards/ota/status", methods=["GET"])
@login_required
@backend_admin_required
def boards_ota_status():
    session = DBSession()
    in_use = _machines_in_use(session)
    status = ota_manager.status()
    status["boards"] = [_board_state(board, in_use) for board in BoardsRepository(session).get_all()]
    return jsonify(status)


@app.route("/boards/ota", methods=["POST"])
@login_required
@backend_admin_required
def boards_ota_start():
    page = redirect(url_for("boards_ota"))

    upload = request.files.get("firmware")
    if upload is None or not upload.filename:
        flash(gettext("Select a firmware image"), "error")
        return page
    try:
        image = FirmwareImage(upload.read(), secure_filename(upload.filename) or "firmware.bin")
    except ValueError:
        flash(gettext("This file is not an ESP32 firmware image"), "error")
        return page

    board_ids = set(request.form.getlist("board_id", type=int))
    if not board_ids:
        flash(gettext("Select at least one board"), "error")
        return page

    session = DBSession()
    in_use = _machines_in_use(session)
    boards = [board for board in BoardsRepository(session).get_all() if board.board_id in board_ids]
    if len(boards) != len(board_ids):
        flash(gettext("Unknown board"), "error")
        return page

    # The board does not supervise its machine during the upload: only idle machines are updated
    unavailable = [board.machine.machine_name for board in boards if not _board_state(board, in_use)["selectable"]]
    if unavailable:
        flash(gettext("Boards offline or with a machine in use: ") + ", ".join(unavailable), "error")
        return page

    if "force" not in request.form:
        other_hardware = [
            board.machine.machine_name for board in boards if not image.is_built_for(board_build(board.fw_version))
        ]
        if other_hardware:
            flash(
                gettext("The image is not the same firmware build as the one running on: ")
                + ", ".join(other_hardware)
                + ". "
                + gettext("Confirm the load of a different build to proceed."),
                "error",
            )
            return page

    default_password, port = _ota_settings()
    password = request.form.get("password", "") or default_password
    targets = [
        OTATarget(board.board_id, board.machine_id, board.machine.machine_name, board.ip_address) for board in boards
    ]
    try:
        ota_manager.start(image, targets, password, port)
    except RuntimeError:
        flash(gettext("A firmware update is already running"), "error")
        return page

    flash(gettext("Firmware update started"), "success")
    return page
