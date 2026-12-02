import json
import os
import secrets
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


# Resolve data files relative to this project so the app works from any terminal location.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
USERS_FILE = DATA_DIR / "users.json"
APPLICATIONS_FILE = DATA_DIR / "applications.json"


def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        DEBUG=False,
    )
    ensure_data_file(USERS_FILE)
    ensure_data_file(APPLICATIONS_FILE)

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    @app.context_processor
    def inject_globals():
        return {"current_user": get_current_user()}

    @app.route("/")
    def index():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        return render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "GET":
            return render_template("register.html")

        name = clean_text(request.form.get("name"), 80)
        email = clean_email(request.form.get("email"))
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        errors = {}

        if len(name) < 2:
            errors["name"] = "Enter your name (at least 2 characters)."
        if not email:
            errors["email"] = "Enter a valid email address."
        if len(password) < 8:
            errors["password"] = "Use at least 8 characters."
        if password != confirm:
            errors["confirm_password"] = "Passwords do not match."

        users = read_json(USERS_FILE)
        if any(user["email"].lower() == email.lower() for user in users):
            errors["email"] = "An account with this email already exists."
        if errors:
            return render_template("register.html", errors=errors, form=request.form), 400

        user = {
            "id": str(uuid4()),
            "name": name,
            "email": email.lower(),
            "password_hash": generate_password_hash(password),
            "created_at": iso_now(),
        }
        users.append(user)
        write_json(USERS_FILE, users)
        session.clear()
        session["user_id"] = user["id"]
        flash("Account created. Welcome to Application Atlas.")
        return redirect(url_for("dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html")

        email = clean_email(request.form.get("email"))
        password = request.form.get("password") or ""
        users = read_json(USERS_FILE)
        user = next((item for item in users if item["email"].lower() == email.lower()), None)

        if not user or not check_password_hash(user["password_hash"], password):
            return render_template(
                "login.html",
                errors={"form": "Email or password is incorrect."},
                form=request.form,
            ), 401

        session.clear()
        session["user_id"] = user["id"]
        return redirect(url_for("dashboard"))

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        session.clear()
        flash("You have been logged out.")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        applications = [
            item for item in read_json(APPLICATIONS_FILE)
            if item.get("user_id") == session["user_id"]
        ]
        applications.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return render_template("dashboard.html", applications=applications)

    @app.route("/applications/new", methods=["GET", "POST"])
    @login_required
    def new_application():
        if request.method == "GET":
            return render_template("application_form.html", application=None)

        application, errors = read_application_form()
        if errors:
            return render_template(
                "application_form.html", application=application, errors=errors
            ), 400

        application.update({
            "id": str(uuid4()),
            "user_id": session["user_id"],
            "created_at": iso_now(),
            "updated_at": iso_now(),
        })
        applications = read_json(APPLICATIONS_FILE)
        applications.append(application)
        write_json(APPLICATIONS_FILE, applications)
        flash("Application saved.")
        return redirect(url_for("dashboard"))

    @app.route("/applications/<application_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_application(application_id):
        applications = read_json(APPLICATIONS_FILE)
        application = find_owned_application(applications, application_id)
        if application is None:
            return render_template("404.html"), 404

        if request.method == "GET":
            return render_template("application_form.html", application=application)

        updated, errors = read_application_form()
        if errors:
            updated["id"] = application["id"]
            return render_template(
                "application_form.html", application=updated, errors=errors
            ), 400

        # Preserve ownership and creation time from the stored record.
        application.update(updated)
        application["updated_at"] = iso_now()
        write_json(APPLICATIONS_FILE, applications)
        flash("Application updated.")
        return redirect(url_for("dashboard"))

    @app.route("/applications/<application_id>/delete", methods=["POST"])
    @login_required
    def delete_application(application_id):
        applications = read_json(APPLICATIONS_FILE)
        application = find_owned_application(applications, application_id)
        if application is None:
            return render_template("404.html"), 404

        applications.remove(application)
        write_json(APPLICATIONS_FILE, applications)
        flash("Application deleted.")
        return redirect(url_for("dashboard"))

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    def get_current_user():
        user_id = session.get("user_id")
        if not user_id:
            return None
        return next((item for item in read_json(USERS_FILE) if item["id"] == user_id), None)

    return app


def ensure_data_file(path):
    # Initialize an empty JSON account list on first run.
    if not path.exists():
        write_json(path, [])


def read_json(path):
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def write_json(path, data):
    # Write a temporary file first, then replace the original to avoid partial JSON writes.
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    temporary.replace(path)


def clean_text(value, limit):
    if value is None:
        return ""
    return " ".join(str(value).strip().split())[:limit]


def clean_email(value):
    email = clean_text(value, 254).lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        return ""
    return email


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def read_application_form():
    """Normalize submitted tracker fields and validate them on the server."""
    application = {
        "role": clean_text(request.form.get("role"), 120),
        "company": clean_text(request.form.get("company"), 120),
        "posting_url": clean_text(request.form.get("posting_url"), 500),
        "applied_on": clean_text(request.form.get("applied_on"), 10),
        "status": clean_text(request.form.get("status"), 30),
        "notes": clean_text(request.form.get("notes"), 2000),
    }
    errors = {}
    if len(application["role"]) < 2:
        errors["role"] = "Enter a role name (at least 2 characters)."
    if len(application["company"]) < 2:
        errors["company"] = "Enter a company name (at least 2 characters)."
    if application["status"] not in {"Saved", "Applied", "Interview", "Offer", "Rejected"}:
        errors["status"] = "Choose a valid status."
    if application["applied_on"]:
        try:
            datetime.strptime(application["applied_on"], "%Y-%m-%d")
        except ValueError:
            errors["applied_on"] = "Enter a valid date."
    if application["posting_url"] and not application["posting_url"].startswith(("http://", "https://")):
        errors["posting_url"] = "Enter a URL starting with http:// or https://."
    return application, errors


def find_owned_application(applications, application_id):
    """Only return an application when its owner matches the signed-in user."""
    return next((
        item for item in applications
        if item.get("id") == application_id
        and item.get("user_id") == session.get("user_id")
    ), None)


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
