"""Routes for the boards: firmware update (OTA) and assignment to a machine."""

# pylint: disable=C0116

from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required
from flask_babel import gettext
from werkzeug.utils import secure_filename

from FabOMatic.conf import FabConfig
from FabOMatic.database.models import Board, Machine, Use
from FabOMatic.database.repositories import BoardsRepository
from FabOMatic.logic.BoardOTA import OTA_DEFAULT_PORT, FirmwareImage, OTAJob, OTATarget, board_build, ota_manager
from FabOMatic.logic.BoardRegistry import UNASSIGNED_MACHINE_ID, board_registry, update_outcome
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


def _known_serial(serial: str | None) -> str:
    """Serial number of a board, empty for the firmwares which do not announce it."""
    return serial if serial and serial != "?" else ""


def _with_outcome(job: dict) -> dict:
    """Add to a finished update what happened next: an accepted image does not tell that the board restarted."""
    job["outcome"] = None
    job["back_as"] = None
    if job["state"] == OTAJob.SUCCESS and job["serial"]:
        board = board_registry.get(job["serial"])
        job["outcome"] = update_outcome(board, job["machine_id"], job["finished_at"])
        if board is not None:
            job["back_as"] = board.machine_id
    return job


def boards_to_configure(session) -> dict:
    """Online boards which need an administrator: without machine, or claiming the machine of another board.

    Returns:
        dict: "unassigned", the boards without machine or with a machine unknown to the backend, and
        "duplicates", the machines claimed by several boards, as (machine, boards) pairs.
    """
    duplicates = []
    for machine_id, boards in sorted(board_registry.duplicates().items()):
        machine = session.get(Machine, machine_id)
        if machine is not None:
            duplicates.append((machine, boards))
    return {"unassigned": board_registry.unassigned(), "duplicates": duplicates}


def online_serials() -> set[str]:
    """Serial numbers of the boards which can receive a machine now: boards_assign refuses the others."""
    return {board.serial for board in board_registry.online()}


@app.route("/boards/assign", methods=["POST"])
@login_required
@backend_admin_required
def boards_assign():
    page = redirect(url_for("system"))

    serial = request.form.get("serial", "").strip()
    machine_id = request.form.get("machine_id", type=int)
    board = board_registry.get(serial)
    if board is None or not board.is_online():
        # The request is not kept by the broker: a board which is off would never receive it
        flash(gettext("This board is not online: it must be switched on to receive its machine"), "error")
        return page

    session = DBSession()
    machine = session.get(Machine, machine_id) if machine_id and machine_id != UNASSIGNED_MACHINE_ID else None
    if machine is None:
        flash(gettext("Select the machine driven by this board"), "error")
        return page

    if _machines_in_use(session) & {board.machine_id}:
        flash(gettext("This board is driving a machine in use: wait for the end of the use"), "error")
        return page

    others = [other.serial for other in board_registry.online_for(machine.machine_id) if other.serial != serial]
    if others:
        flash(
            gettext("This machine already has a board online: ") + ", ".join(others) + ". "
            + gettext("Switch it off or give it another machine first."),
            "error",
        )
        return page

    if app.backend.getMapper().assignBoard(serial, machine.machine_id):
        flash(
            gettext("Machine sent to the board, which restarts: it appears in the boards list within a minute.")
            + f" ({serial} → {machine.machine_name})",
            "success",
        )
    else:
        flash(gettext("The request could not be sent to the board (MQTT broker)"), "error")
    return page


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
    status["jobs"] = [_with_outcome(job) for job in status["jobs"]]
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
        OTATarget(
            board.board_id, board.machine_id, board.machine.machine_name, board.ip_address, _known_serial(board.serial)
        )
        for board in boards
    ]
    try:
        ota_manager.start(image, targets, password, port)
    except RuntimeError:
        flash(gettext("A firmware update is already running"), "error")
        return page

    flash(gettext("Firmware update started"), "success")
    return page
