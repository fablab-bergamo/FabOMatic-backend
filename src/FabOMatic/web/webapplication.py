""" This module contains the web application and common functions. """

# pylint: disable=C0116

from datetime import datetime
import hmac
import logging
import os
import secrets

from flask import Flask, render_template, request, g, session, has_request_context
from flask_login import current_user
from flask_babel import gettext, format_datetime
from flask_babel import get_locale as babel_get_locale
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import NoResultFound
from FabOMatic.database.models import Base, Use
from FabOMatic.conf import FabConfig
from FabOMatic.database.repositories import MachineRepository
from flask_babel import Babel
import flask_excel as excel

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLASK_TEMPLATES_FOLDER = os.path.join(MODULE_DIR, "flask_app", "templates")
FLASK_STATIC_FOLDER = os.path.join(MODULE_DIR, "flask_app", "static")
UPLOAD_FOLDER = os.path.join(MODULE_DIR, "flask_app", "upload")
ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}

app = Flask(__name__, template_folder=FLASK_TEMPLATES_FOLDER, static_folder=FLASK_STATIC_FOLDER)
app.config["SECRET_KEY"] = FabConfig.getSecretKey()
# The application is only served over HTTPS. Lax: the session cookie is not sent with a form posted by
# another site (browsers which ignore SameSite are covered by the CSRF token below).
app.config["SESSION_COOKIE_SECURE"] = True
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Tests post without loading the form first: they switch this off, except the ones about the token itself
app.config["CSRF_ENABLED"] = True

CSRF_SESSION_KEY = "_csrf_token"
CSRF_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"

engine = create_engine(FabConfig.getDatabaseUrl(), echo=False)
Base.metadata.bind = engine
_session_factory = sessionmaker(bind=engine)


def DBSession():
    """Open a database session.

    During a request the session is closed when the request ends, so a route that does not close it
    does not keep a connection out of the pool. Outside a request the caller closes it.
    """
    db_session = _session_factory()
    if has_request_context():
        if "db_sessions" not in g:
            g.db_sessions = []
        g.db_sessions.append(db_session)
    return db_session


@app.teardown_request
def close_db_sessions(_exception=None):
    """Give back the connections of the sessions opened during the request, also after an error."""
    for db_session in g.pop("db_sessions", []):
        db_session.close()


def csrf_token() -> str:
    """Token which every form posts back (see the csrf_field macro), kept in the session of the browser.

    A page of another site can make the browser of a logged-in administrator post a form to the backend,
    but it cannot read this token: the request is refused.
    """
    if CSRF_SESSION_KEY not in session:
        session[CSRF_SESSION_KEY] = secrets.token_urlsafe(32)
    return session[CSRF_SESSION_KEY]


@app.before_request
def csrf_protect():
    """Refuse the requests which change something (everything but GET) without the token of the session."""
    if request.method in ("GET", "HEAD", "OPTIONS") or not app.config["CSRF_ENABLED"]:
        return None
    expected = session.get(CSRF_SESSION_KEY, "")
    sent = request.form.get(CSRF_FIELD) or request.headers.get(CSRF_HEADER) or ""
    if expected and hmac.compare_digest(expected.encode(), sent.encode()):
        return None
    logging.warning(
        "Refused %s %s from %s: missing or wrong CSRF token", request.method, request.path, request.remote_addr
    )
    return gettext("This form has expired. Go back, reload the page and try again."), 400


@app.after_request
def no_store(response):
    """Pages of a logged-in user hold personal data: browsers and proxies must not keep a copy."""
    if request.endpoint != "static" and current_user and current_user.is_authenticated:
        response.headers["Cache-Control"] = "no-store"
    return response


# Init various extensions

excel.init_excel(app)

# Columns which never leave the server in an export
EXPORT_HIDDEN_COLUMNS = {"password_hash"}


def export_tables(db_session, models: list, file_name: str):
    """Excel file with one sheet per table, named after the table, without the hidden columns."""
    book = {}
    for model in models:
        columns = sorted(column.key for column in model.__table__.columns if column.key not in EXPORT_HIDDEN_COLUMNS)
        rows = [[getattr(record, column) for column in columns] for record in db_session.query(model)]
        book[model.__tablename__] = [columns] + rows
    return excel.make_response_from_book_dict(book, "xlsx", file_name=file_name)


def supported_languages() -> list[str]:
    """Languages for which a translation catalog is installed."""
    return [str(translation) for translation in babel.list_translations()]


def get_locale():
    # if the user has set up the language manually it will be stored in the session,
    # so we use the locale from the user settings
    translations = supported_languages()
    # A session can hold a language that is not (or no longer) available: fall back to the browser's
    language = session.get("language")
    if language in translations:
        return language

    return request.accept_languages.best_match(translations)


def get_timezone():
    user = getattr(g, "user", None)
    if user is not None:
        return user.timezone


babel = Babel(
    app,
    locale_selector=get_locale,
    timezone_selector=get_timezone,
    default_timezone="Europe/Rome",
    default_locale="it",
    default_translation_directories=os.path.join(MODULE_DIR, "translations"),
)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def timestamp_to_datetime(value):
    return datetime.fromtimestamp(value)


# Add the filter to Jinja2's environment
app.jinja_env.filters["timestamp_to_datetime"] = timestamp_to_datetime


# Custom filter for datetime formatting
@app.template_filter("datetimeformat")
def datetimeformat(value, format="medium"):
    """Format a timestamp (server local time) following the conventions of the current language."""
    if value is None:
        return "-"
    if not isinstance(value, datetime):
        value = datetime.fromtimestamp(value)
    return format_datetime(value, format, rebase=False)


@app.template_filter("format_hours")
def format_hours(value):
    if value is None:
        return "-"

    hours = int(value)
    minutes = int((value % 1) * 60)

    if hours > 1:
        hour_text = gettext("hours")
    else:
        hour_text = gettext("hour")

    if minutes > 1:
        minutes_text = gettext("minutes")
    else:
        minutes_text = gettext("minute")

    if hours == 0:
        if minutes == 0:
            return "-"
        return f"{minutes} {minutes_text}"

    return f"{hours} {hour_text} {minutes} {minutes_text}"


@app.template_filter("time_since")
def time_since(dt):
    now = datetime.now()

    if not isinstance(dt, datetime):
        try:
            value = int(dt)
            dt = datetime.fromtimestamp(value)
        except ValueError:
            dt = datetime.strptime(dt, "%Y-%m-%d %H:%M:%S")

    diff = now - dt
    seconds = int(abs(diff.total_seconds()))

    if seconds < 60:
        if seconds > 1:
            return f"{seconds} " + gettext("seconds ago")
        else:
            return f"{seconds} " + gettext("second ago")
    elif seconds < 3600:
        if seconds // 60 > 1:
            return f"{seconds // 60} " + gettext("minutes ago")
        else:
            return f"{seconds // 60} " + gettext("minute ago")
    elif seconds < 86400:
        if seconds // 3600 > 1:
            return f"{seconds // 3600} " + gettext("hours ago")
        else:
            return f"{seconds // 3600} " + gettext("hour ago")
    else:
        if seconds // 86400 > 1:
            return f"{seconds // 86400} " + gettext("days ago")

    return f"{seconds // 86400} " + gettext("day ago")


@app.context_processor
def inject_object():
    role = getattr(current_user, "role", None) if current_user and current_user.is_authenticated else None
    return {
        "backend": app.backend,
        "locale": str(babel_get_locale() or "en"),
        "is_backend_admin": bool(role and role.backend_admin),
        "csrf_token": csrf_token,
    }


@app.errorhandler(NoResultFound)
def record_not_found(_error):
    """Routes look records up with .one(): an unknown id is a 404, not a server error."""
    return gettext("Record not found"), 404


# Define routes
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/about")
def about():
    with DBSession() as session:
        machine_repo = MachineRepository(session)
        machines = machine_repo.get_all()
        # One query for all the machines in use, instead of walking each machine's whole history
        active_users = {
            use.machine_id: use.user
            for use in session.query(Use).filter(Use.end_timestamp.is_(None)).order_by(Use.use_id)
        }
        for mac in machines:
            setattr(mac, "maintenance_needed", machine_repo.getMachineMaintenanceNeeded(mac.machine_id)[0])
            setattr(mac, "current_user", active_users.get(mac.machine_id))
        # Names and network details are only shown to logged-in users: this page is public.
        return render_template("about.html", machines=machines, show_details=current_user.is_authenticated)
