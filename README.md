# Application Atlas

A private application tracker for co-op and internship students. Keep the posting, resume version, deadline, status, notes, and recruiter interactions together for interview preparation.

## Team

- Yazan Ibrahim

## Tech stack

- Python with Flask and Jinja templates
- HTML, responsive CSS, and JavaScript
- Local JSON files for persistence

## Features

- Register and log in with hashed passwords and Flask sessions.
- Create, view, edit, and delete applications stored in local JSON files.
- Keep each user's applications private from other accounts.
- Save posting text, deadlines, and the resume-version label used.
- Record status changes, interviews, recruiter contacts, and follow-ups.
- Search applications and filter by status or upcoming/overdue deadlines.
- Validate form data in the browser and on the server.

## Setup and run

Requires Python 3.9 or newer. From the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\python.exe app.py
```

Run these commands in PowerShell with the terminal open in the project folder. Open http://127.0.0.1:5000. The app creates `data\users.json` and `data\applications.json` on first run. These files are local and excluded from Git.

For local HTTP development, leave `COOKIE_SECURE` unset. Set `COOKIE_SECURE=1` only when serving the app over HTTPS. Set `SECRET_KEY` to a persistent random value when you want sessions to survive app restarts.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```