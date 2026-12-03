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
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
.\.venv\Scripts\python.exe app.py
```

Run these commands in PowerShell with the terminal open in the project folder. Open http://127.0.0.1:5000. The app creates `data\users.json` and `data\applications.json` on first run. These files are local and excluded from Git.

For local HTTP development, leave `COOKIE_SECURE` unset. Set `COOKIE_SECURE=1` only when serving the app over HTTPS. Set `SECRET_KEY` to a persistent random value when you want sessions to survive app restarts.

## Deploy on Debian with HTTPS

This setup runs one Gunicorn worker behind Caddy. One worker avoids concurrent JSON-file writes; this local-file storage is intended for a small demo, not a multi-worker service. No domain or DNS registration is needed: current Let's Encrypt supports short-lived certificates for public IP addresses, and Caddy renews them automatically. This requires a public IPv4 address and external TCP port 443 forwarded to the server. If your ISP uses CGNAT, router port forwarding alone will not make the server reachable.

The supplied Caddyfile binds only to the server's LAN IP on port 443, avoiding the existing Tailscale listener on its separate IP. It sets the public IP as Caddy's default SNI for clients that do not send SNI when connecting by IP. HTTP redirects and the HTTP-01 certificate challenge are disabled, so Pi-hole can keep port 80. TLS-ALPN validation uses port 443.

1. Install Python tools and the current stable Caddy release. Caddy 2.10.1 or later is required for IP certificates. These are Caddy's official Debian package-repository commands:

   ```sh
   sudo apt update
   sudo apt install -y git python3-venv openssl curl gnupg debian-keyring debian-archive-keyring apt-transport-https
   curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
   curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
   sudo chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
   sudo apt update
   sudo apt install -y caddy
   caddy version
   ```

2. Create the service account and install the project. Replace `<REPOSITORY_URL>` with the Git URL for this repo. If the repo is private, configure Git authentication for your account; do not put a token in the URL.

   ```sh
   sudo adduser --system --group --home /opt/application-atlas --no-create-home application-atlas
   sudo git clone <REPOSITORY_URL> /opt/application-atlas
   sudo python3 -m venv /opt/application-atlas/.venv
   sudo /opt/application-atlas/.venv/bin/pip install -r /opt/application-atlas/requirements.txt
   sudo chown -R root:application-atlas /opt/application-atlas
   sudo chmod -R g+rX /opt/application-atlas
   ```

3. Generate a persistent secret outside the repository and restrict access to it:

   ```sh
   sudo install -d -m 0750 -o root -g application-atlas /etc/application-atlas
   sudo sh -c 'printf "SECRET_KEY=%s\n" "$(openssl rand -hex 32)" > /etc/application-atlas/application-atlas.env'
   sudo chown root:application-atlas /etc/application-atlas/application-atlas.env
   sudo chmod 0640 /etc/application-atlas/application-atlas.env
   ```

4. Install and start the systemd service:

   ```sh
   sudo install -m 0644 /opt/application-atlas/deploy/application-atlas.service /etc/systemd/system/application-atlas.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now application-atlas
   sudo systemctl status application-atlas
   ```

5. Find the server's public IPv4 address from your router's connection status and its LAN IP from your router's device list. Copy the template directly to Caddy's server-only configuration and replace both placeholders there. Do not put either address in the repository's `deploy/Caddyfile`:

   ```sh
   sudo cp /opt/application-atlas/deploy/Caddyfile /etc/caddy/Caddyfile
   sudoedit /etc/caddy/Caddyfile
   ```

   In `/etc/caddy/Caddyfile`, replace both occurrences of `PUBLIC_IP_ADDRESS` with the public IPv4 address, and replace `LAN_SERVER_IP` with the server's LAN IP (for example, `192.168.1.50`). Then validate the config and start Caddy:

   ```sh
   sudo caddy validate --config /etc/caddy/Caddyfile
   sudo systemctl enable --now caddy
   ```

   In your router, create one port-forward rule: external TCP port 443 to the Debian server's reserved LAN IP, internal port 443. Allow TCP port 443 through the Debian firewall if one is enabled. Do not expose port 8000; Gunicorn listens only on localhost. Then open `https://<your-public-ip>`. HTTP on port 80 will not redirect to HTTPS.

This first-time command enables and starts Caddy. For later configuration changes, validate the file and run `sudo systemctl reload caddy`. If Caddy fails to start, inspect `sudo systemctl status caddy --no-pager -l` and `sudo journalctl -u caddy -n 50 --no-pager`.

The IP certificate is short-lived (about six days); Caddy renews it automatically while the public IP remains reachable on port 443. If either IP changes, update `/etc/caddy/Caddyfile` on the server and reload Caddy. Caddy's automatic IP certificate support is available in version 2.10.1 and later; see [Let's Encrypt's IP certificate announcement](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability.html) and [Caddy's automatic HTTPS documentation](https://caddyserver.com/docs/automatic-https).

The app stores JSON data in `/var/lib/application-atlas`, owned by its service account and preserved across code updates. Back up this directory separately. Check logs with `sudo journalctl -u application-atlas` and `sudo journalctl -u caddy`. To update, pull/copy the new code into `/opt/application-atlas`, reinstall requirements, and restart the service. Keep `SECRET_KEY` unchanged to preserve existing sessions.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```