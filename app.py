import json
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash


# Resolve data files relative to this project so the app works from any terminal location.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR") or BASE_DIR / "data").expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)
USERS_FILE = DATA_DIR / "users.json"
APPLICATIONS_FILE = DATA_DIR / "applications.json"
APPLICATION_STATUSES = {"Saved", "Applied", "Interview", "Offer", "Rejected"}
EVENT_TYPES = {"Interview", "Follow-up", "Recruiter contact", "Other"}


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

    @app.before_request
    def protect_form_submissions():
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return
        expected = session.get("_csrf_token")
        supplied = request.form.get("_csrf_token", "")
        if not expected or not secrets.compare_digest(expected, supplied):
            abort(400)

    @app.context_processor
    def inject_globals():
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return {
            "current_user": get_current_user(),
            "csrf_token": session["_csrf_token"],
        }

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("400.html"), 400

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

    @app.route("/account/export")
    @login_required
    def export_account_data():
        user = get_current_user()
        if user is None:
            return redirect(url_for("login"))
        applications = [
            item for item in read_json(APPLICATIONS_FILE)
            if item.get("user_id") == user["id"]
        ]
        response = jsonify({
            "exported_at": iso_now(),
            "account": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
            },
            "applications": applications,
        })
        response.headers["Content-Disposition"] = (
            "attachment; filename=application-atlas-export.json"
        )
        return response

    @app.route("/account/delete", methods=["POST"])
    @login_required
    def delete_account():
        user = get_current_user()
        if user is None or not check_password_hash(
            user["password_hash"], request.form.get("password", "")
        ):
            flash("Password incorrect. Account was not deleted.")
            return redirect(url_for("dashboard"))

        users = [
            item for item in read_json(USERS_FILE)
            if item.get("id") != user["id"]
        ]
        applications = [
            item for item in read_json(APPLICATIONS_FILE)
            if item.get("user_id") != user["id"]
        ]
        write_json(APPLICATIONS_FILE, applications)
        write_json(USERS_FILE, users)
        session.clear()
        flash("Your account and application data were deleted.")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        applications = [
            item for item in read_json(APPLICATIONS_FILE)
            if item.get("user_id") == session["user_id"]
        ]
        search = clean_text(request.args.get("q"), 100)
        status_filter = request.args.get("status", "all")
        deadline_filter = request.args.get("deadline", "all")
        if status_filter != "all" and status_filter not in APPLICATION_STATUSES:
            abort(400)
        if deadline_filter not in {"all", "upcoming", "overdue"}:
            abort(400)

        today = date.today()
        filtered = []
        for item in applications:
            item.setdefault("events", [])
            deadline = parse_date(item.get("deadline", ""))
            item["deadline_label"] = format_deadline(deadline, today)
            if search and search.casefold() not in (
                f"{item.get('role', '')} {item.get('company', '')} "
                f"{item.get('resume_version', '')} {item.get('notes', '')} "
                f"{item.get('posting_text', '')}".casefold()
            ):
                continue
            if status_filter != "all" and item.get("status") != status_filter:
                continue
            if deadline_filter == "upcoming" and not (
                deadline and today <= deadline <= today + timedelta(days=7)
            ):
                continue
            if deadline_filter == "overdue" and not (deadline and deadline < today):
                continue
            filtered.append(item)

        if deadline_filter == "upcoming":
            filtered.sort(key=lambda item: item.get("deadline", ""))
        else:
            filtered.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return render_template(
            "dashboard.html",
            applications=filtered,
            search=search,
            status_filter=status_filter,
            deadline_filter=deadline_filter,
            statuses=sorted(APPLICATION_STATUSES),
        )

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

        application_record = {
            **application,
            "id": str(uuid4()),
            "user_id": session["user_id"],
            "created_at": iso_now(),
            "updated_at": iso_now(),
            "events": [{
                "id": str(uuid4()),
                "type": "Status",
                "occurred_on": date.today().isoformat(),
                "note": f"Status set to {application['status']}.",
                "created_at": iso_now(),
            }],
        }
        applications = read_json(APPLICATIONS_FILE)
        applications.append(application_record)
        write_json(APPLICATIONS_FILE, applications)
        flash("Application saved.")
        return redirect(url_for("dashboard"))

    @app.route("/applications/<application_id>")
    @login_required
    def application_detail(application_id):
        application = find_owned_application(
            read_json(APPLICATIONS_FILE), application_id
        )
        if application is None:
            return render_template("404.html"), 404
        application.setdefault("events", [])
        application["events"].sort(
            key=lambda event: (
                event.get("occurred_on", ""),
                event.get("created_at", ""),
            )
        )
        return render_template(
            "application_detail.html",
            application=application,
            event_types=sorted(EVENT_TYPES),
            event_form={},
            today=date.today().isoformat(),
        )

    @app.route("/applications/<application_id>/events", methods=["POST"])
    @login_required
    def add_application_event(application_id):
        applications = read_json(APPLICATIONS_FILE)
        application = find_owned_application(applications, application_id)
        if application is None:
            return render_template("404.html"), 404

        event_type = clean_text(request.form.get("type"), 30)
        occurred_on = clean_text(request.form.get("occurred_on"), 10)
        note = clean_text(request.form.get("note"), 1000)
        errors = {}
        if event_type not in EVENT_TYPES:
            errors["type"] = "Choose a valid interaction type."
        if not parse_date(occurred_on):
            errors["occurred_on"] = "Enter a valid date."
        if not note:
            errors["note"] = "Describe the interaction."

        if errors:
            application.setdefault("events", [])
            application["events"].sort(
                key=lambda event: (
                    event.get("occurred_on", ""),
                    event.get("created_at", ""),
                )
            )
            return render_template(
                "application_detail.html",
                application=application,
                event_types=sorted(EVENT_TYPES),
                event_form=request.form,
                event_errors=errors,
                today=date.today().isoformat(),
            ), 400

        application.setdefault("events", []).append({
            "id": str(uuid4()),
            "type": event_type,
            "occurred_on": occurred_on,
            "note": note,
            "created_at": iso_now(),
        })
        application["updated_at"] = iso_now()
        write_json(APPLICATIONS_FILE, applications)
        flash("Interaction added.")
        return redirect(url_for("application_detail", application_id=application_id))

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
        old_status = application["status"]
        application.update(updated)
        application.setdefault("events", [])
        if old_status != application["status"]:
            application["events"].append({
                "id": str(uuid4()),
                "type": "Status",
                "occurred_on": date.today().isoformat(),
                "note": f"Status changed from {old_status} to {application['status']}.",
                "created_at": iso_now(),
            })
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
            data = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Unable to read valid JSON data from {path}.") from error
    if not isinstance(data, list):
        raise RuntimeError(f"Expected a JSON list in {path}.")
    return data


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
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return ""
    return email


def parse_date(value):
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
        return parsed if parsed.isoformat() == value else None
    except ValueError:
        return None


def format_deadline(deadline, today):
    if deadline is None:
        return ""
    days_left = (deadline - today).days
    if days_left < 0:
        return f"Overdue by {abs(days_left)} days"
    if days_left == 0:
        return "Due today"
    if days_left == 1:
        return "Due tomorrow"
    return f"Due in {days_left} days"


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def read_application_form():
    """Normalize submitted tracker fields and validate them on the server."""
    application = {
        "role": clean_text(request.form.get("role"), 120),
        "company": clean_text(request.form.get("company"), 120),
        "posting_url": clean_text(request.form.get("posting_url"), 500),
        "applied_on": clean_text(request.form.get("applied_on"), 10),
        "deadline": clean_text(request.form.get("deadline"), 10),
        "resume_version": clean_text(request.form.get("resume_version"), 100),
        "posting_text": (request.form.get("posting_text") or "").strip()[:20000],
        "status": clean_text(request.form.get("status"), 30),
        "notes": clean_text(request.form.get("notes"), 2000),
    }
    errors = {}
    if len(application["role"]) < 2:
        errors["role"] = "Enter a role name (at least 2 characters)."
    if len(application["company"]) < 2:
        errors["company"] = "Enter a company name (at least 2 characters)."
    if application["status"] not in APPLICATION_STATUSES:
        errors["status"] = "Choose a valid status."
    for field in ("applied_on", "deadline"):
        if application[field] and not parse_date(application[field]):
            errors[field] = "Enter a valid date."
    if application["posting_url"]:
        try:
            parsed_url = urlsplit(application["posting_url"])
            valid_url = (
                parsed_url.scheme in {"http", "https"}
                and bool(parsed_url.hostname)
            )
        except ValueError:
            valid_url = False
        if not valid_url:
            errors["posting_url"] = "Enter a valid http:// or https:// URL."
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
