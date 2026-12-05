import logging
from functools import wraps
from threading import Thread
from flask_login import LoginManager, current_user, login_user, logout_user, login_required
from flask import abort, render_template, request, redirect, url_for, flash
from sqlalchemy.orm import joinedload
from .webapplication import DBSession, app
from FabOMatic.database.models import User
from FabOMatic.conf import FabConfig
from flask_mail import Mail, Message
from flask_babel import gettext
from .authentik_oauth import authentik, is_authentik_enabled, is_password_fallback_allowed, get_user_by_email

login_manager = LoginManager()
login_manager.init_app(app)


def backend_admin_required(f):
    """Require the logged-in user's role to have backend_admin set.

    Must be applied together with (and after) @login_required, since it assumes
    current_user is already authenticated and only checks the role.
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not (current_user.is_authenticated and current_user.role and current_user.role.backend_admin):
            abort(403)
        return f(*args, **kwargs)

    return decorated_function


app.config["MAIL_SERVER"] = FabConfig.getSetting("email", "server")
app.config["MAIL_PORT"] = FabConfig.getSetting("email", "port")
app.config["MAIL_USE_TLS"] = FabConfig.getSetting("email", "use_tls")
app.config["MAIL_USERNAME"] = FabConfig.getSetting("email", "username")
app.config["MAIL_PASSWORD"] = FabConfig.getSetting("email", "password")
app.config["MAIL_DEFAULT_SENDER"] = FabConfig.getSetting("email", "sender")
# Add timeouts to prevent indefinite hanging on connection failures
app.config["MAIL_CONNECT_TIMEOUT"] = 10  # 10 seconds to establish connection
app.config["MAIL_SEND_TIMEOUT"] = 30  # 30 seconds to send email

mail = Mail(app)

SALT = b"fablab-bg"


@login_manager.user_loader
def load_user(user_id):
    with DBSession() as session:
        # Eager-load role: the User is detached once this session closes, and
        # backend_admin_required (authentication.py) reads current_user.role on
        # every request, which would otherwise trigger a lazy load and raise
        # DetachedInstanceError.
        user = session.get(User, int(user_id), options=[joinedload(User.role)])
        # Returning None logs out sessions of users deleted or disabled after they logged in
        return user if user is not None and user.can_login() else None


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        # Check if password fallback is allowed
        if not is_password_fallback_allowed():
            flash(gettext("Password login is disabled. Please use SSO."), "warning")
            return redirect(url_for("login"))

        with DBSession() as session:
            email = request.form.get("email", "").strip()
            user = session.query(User).filter_by(email=email, deleted=False).first() if email else None
            if user and user.can_login() and user.check_password(request.form.get("password", "")):
                # Now check the user role
                if user.role.backend_admin or user.role.authorize_all:
                    login_user(user)
                    logging.info("User %s logged in", user.email)
                    return redirect(url_for("about"))
                else:
                    logging.warning("User %s does not have a role with backend administration permission.", user.email)
                    flash(gettext("Your user does not have a role with backend administration permission."), "danger")
                    return redirect(url_for("login"))
            else:
                logging.warning("Failed login attempt for user %s", email)
                flash(gettext("Wrong username or password."), "danger")
                return redirect(url_for("login"))
    return render_template(
        "login.html", authentik_enabled=is_authentik_enabled(), password_fallback_allowed=is_password_fallback_allowed()
    )


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash(gettext("You have been logged out."), "success")
    return redirect(url_for("login"))


def send_async_email(app, msg):
    """Send email in background thread with app context."""
    with app.app_context():
        try:
            logging.info("Attempting to send password reset email via SMTP (server: %s, port: %s)",
                        app.config.get("MAIL_SERVER"), app.config.get("MAIL_PORT"))
            mail.send(msg)
            logging.info("Password reset email sent successfully to: %s", msg.recipients)
        except Exception as e:
            logging.error("Failed to send password reset email in background thread: %s (type: %s)",
                         str(e), type(e).__name__)
            logging.error("SMTP configuration - Server: %s, Port: %s, TLS: %s",
                         app.config.get("MAIL_SERVER"), app.config.get("MAIL_PORT"),
                         app.config.get("MAIL_USE_TLS"))


def send_reset_email(user: User) -> bool:
    """
    Send password reset email asynchronously.
    Returns True immediately if email is queued, False if there's an error creating the message.
    """
    try:
        token = user.get_reset_token(app.config["SECRET_KEY"], SALT)
        msg = Message("Password Reset Request", recipients=[user.email])
        msg.body = f"""To reset your password, visit the following link:
                {url_for('reset_token', token=token, _external=True)}

                If you did not make this request then simply ignore this email and no changes will be made.
                """
        # Send email in background thread to avoid blocking the web request
        Thread(target=send_async_email, args=(app, msg)).start()
        logging.info("Password reset email queued for %s", user.email)
        return True
    except Exception as e:
        logging.error("Failed to queue password reset email for %s: %s", user.email, str(e))
        return False


@app.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email_input = request.form.get("email", "").strip()
        logging.info("Password reset requested for email: %s", email_input)

        with DBSession() as session:
            user = session.query(User).filter_by(email=email_input, deleted=False).first() if email_input else None
            if user and user.can_login():
                logging.info("User found (ID: %d) for password reset: %s", user.user_id, email_input)
                if send_reset_email(user):
                    flash(gettext("Email sent with instructions to reset your password."), "info")
                else:
                    flash(gettext("Failed to send email. Please contact an administrator."), "danger")
                return redirect(url_for("login"))
            else:
                logging.warning("Password reset failed - no user found with email: %s", email_input)
                flash(gettext("No user found with this email."), "danger")
                return redirect(url_for("login"))
    return render_template("forgot_password.html")


@app.route("/reset_token/<token>", methods=["GET", "POST"])
def reset_token(token):
    user_id = User.verify_reset_token(token, app.config["SECRET_KEY"], SALT)
    if not user_id:
        flash(gettext("That is an invalid or expired token"), "warning")
        return redirect(url_for("forgot_password"))
    if request.method == "POST":
        with DBSession() as session:
            user = session.get(User, user_id)
            if user is None or not user.can_login():
                flash(gettext("That is an invalid or expired token"), "warning")
                return redirect(url_for("forgot_password"))
            user.set_password(request.form["password"])
            session.commit()
            flash(gettext("Your password has been updated! You are now able to log in"), "success")
            return redirect(url_for("login"))
    return render_template("reset_token.html", title="Reset Password")


@app.route("/auth/login")
def auth_login():
    """Redirect to Authentik for authentication."""
    if not is_authentik_enabled():
        flash(gettext("SSO is not enabled"), "danger")
        return redirect(url_for("login"))

    redirect_uri = url_for("auth_callback", _external=True)
    logging.info("Initiating Authentik SSO login, redirect URI: %s", redirect_uri)
    return authentik.authorize_redirect(redirect_uri)


@app.route("/auth/callback")
def auth_callback():
    """Handle OAuth callback from Authentik."""
    if not is_authentik_enabled():
        flash(gettext("SSO is not enabled"), "danger")
        return redirect(url_for("login"))

    try:
        # Exchange authorization code for access token
        logging.info("Processing Authentik OAuth callback")
        token = authentik.authorize_access_token()

        # Get user info from Authentik
        user_info = token.get("userinfo")
        if not user_info:
            user_info = authentik.userinfo(token=token)

        email = user_info.get("email")
        logging.info("Authentik SSO: Received user info for email: %s", email)

        if not email:
            logging.error("Authentik SSO: No email in user info")
            flash(gettext("Authentication failed: no email provided"), "danger")
            return redirect(url_for("login"))

        # Match user by email
        user = get_user_by_email(email)

        if not user:
            flash(
                gettext("No authorized account found for your email. Please contact an administrator."), "danger"
            )
            return redirect(url_for("login"))

        # Log in the user
        login_user(user)
        logging.info("User %s logged in via Authentik SSO", user.email)
        flash(gettext("Successfully logged in via SSO"), "success")
        return redirect(url_for("about"))

    except Exception as e:
        logging.error("Authentik SSO error: %s", str(e), exc_info=True)
        flash(gettext("Authentication failed. Please try again or use password login."), "danger")
        return redirect(url_for("login"))
