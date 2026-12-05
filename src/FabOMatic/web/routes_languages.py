from flask import session, redirect, url_for
from .webapplication import app, supported_languages


@app.route("/language/<lang>")
def set_language(lang=None):
    # Only languages with a translation catalog can be selected: an unknown code is ignored
    if lang in supported_languages():
        session["language"] = lang
    return redirect(url_for("about"))
