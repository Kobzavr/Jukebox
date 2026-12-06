# AGENTS.md — AI Agent Orientation & Deployment Guide

This file is written for AI coding agents (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, etc.) helping a user install, deploy, configure, or troubleshoot **Jukebox** on a Raspberry Pi or any Linux host.

## Project Overview

**Jukebox** is a lightweight, self-hosted party music server (FastAPI + headless `mpv` + SQLite WAL + React/Tailwind SPA).

- `backend/app/` — FastAPI server, SQLite WAL queue (`queue_service.py`), `mpv` JSON IPC player (`player.py`), `yt-dlp` LRU audio cache (`cache.py`), YouTube Music/YouTube/SoundCloud/Spotify search (`search.py`), AI + YT Music Radio recommender (`recommender.py`), BlueZ (`bluetooth.py`), PipeWire (`audio.py`), SVG QR generator (`qr.py`), settings & Quiet Hours (`settings_store.py`).
- `backend/requirements.txt` — Python dependencies.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS v4 SPA (built into `frontend/dist/` and served statically by FastAPI).
- `systemd/jukebox.service` — `systemd --user` service unit template.
- `deploy.ps1` — Optional Windows PowerShell script to build the frontend locally and deploy to a remote Linux/RPi host via SSH/SCP.

## Critical Constraints (Read Before Acting)

1. **Low-RAM Hosts (e.g. Raspberry Pi 3B+ with 1 GB RAM)**:
   - Do **not** run `npm run build` on a 1 GB RAM device; it will likely OOM. Build `frontend/` on the user's workstation and transfer `frontend/dist/` to the target host.
   - Always run Uvicorn with `--workers 1`.
2. **Use `systemd --user` (NOT root / system service, NOT Docker)**:
   - PipeWire and WirePlumber run in the user's systemd session. Running Jukebox as a `systemd --user` service with `sudo loginctl enable-linger "$USER"` ensures `mpv` and `wpctl` can see PipeWire and Bluetooth A2DP speakers seamlessly.
3. **Python Virtual Environment (PEP 668)**:
   - Modern Debian/Ubuntu/Raspberry Pi OS blocks global `pip install`. Always install into `.venv` using `uv` (`uv venv` + `uv pip install`).
4. **Safe Verification**:
   - Do **not** connect Bluetooth speakers or start audible music playback during automated verification unless the user explicitly asks you to.

## Step-by-Step Deployment Playbook

### Step 1: Inspect the Target Host
Check OS, RAM, Python, `uv`, audio/Bluetooth tools, and lingering:
```bash
uname -a
free -h
python3 --version
for cmd in git mpv ffmpeg wpctl bluetoothctl uv; do printf "%-13s: %s\n" "$cmd" "$(which $cmd 2>/dev/null || echo MISSING)"; done
systemctl --user is-active pipewire wireplumber || true
systemctl is-active bluetooth || true
loginctl show-user "$USER" -p Linger
```

### Step 2: Install Missing System Dependencies
On Debian / Ubuntu / Raspberry Pi OS (requires `sudo`; ask the user to run this if passwordless sudo is unavailable):
```bash
sudo apt update && sudo apt install -y git mpv ffmpeg bluez pipewire wireplumber
sudo loginctl enable-linger "$USER"
```
If `uv` is missing:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Step 3: Set Up Backend with `uv`
From the repository root (`$APP_DIR`, e.g. `~/jukebox`):
```bash
uv venv .venv
uv pip install --python .venv/bin/python -r backend/requirements.txt
```

### Step 4: Build the Frontend
- If the host has >= 2 GB RAM and Node.js 20+:
  ```bash
  cd frontend && npm ci && npm run build && cd ..
  ```
- If the host has <= 1 GB RAM (e.g. Raspberry Pi 3B+): run `npm ci && npm run build` on the local workstation and copy `frontend/dist/` to `$APP_DIR/frontend/dist/`.

### Step 5: Install & Start the `systemd --user` Service
Update paths in `systemd/jukebox.service` if the target user/path is not `/home/admin/jukebox`, then install:
```bash
mkdir -p ~/.config/systemd/user "$APP_DIR/data"
sed "s|/home/admin/jukebox|$APP_DIR|g" systemd/jukebox.service > ~/.config/systemd/user/jukebox.service
systemctl --user daemon-reload
systemctl --user enable --now jukebox
```

### Step 6: Verify Deployment (Silent / Non-Destructive)
Confirm the service, `mpv` IPC socket, search, QR, and static SPA all respond cleanly:
```bash
systemctl --user is-active jukebox
curl -fsS http://127.0.0.1:8080/api/health
curl -fsS http://127.0.0.1:8080/api/state
curl -fsS http://127.0.0.1:8080/api/qr | grep -q "<svg" && echo "QR: OK"
curl -fsS -o /dev/null -w "GET / -> %{http_code}\n" http://127.0.0.1:8080/
curl -fsS -o /dev/null -w "GET /admin -> %{http_code}\n" http://127.0.0.1:8080/admin
curl -fsS -o /dev/null -w "GET /display -> %{http_code}\n" http://127.0.0.1:8080/display
free -h
```
Expected `/api/health` response: `{"status":"ok","mpv_connected":true}`.

### Step 7: Hand Off to the User
Determine the host's LAN IP (`hostname -I | awk '{print $1}'`) and give the user:
- First-time setup: `http://<LAN_IP>:8080/setup`
- Admin panel: `http://<LAN_IP>:8080/admin` (connect Bluetooth speaker, pick RU/EN language, configure party toggles & Quiet Hours)
- Guest page: `http://<LAN_IP>:8080/`
- TV / Projector mode: `http://<LAN_IP>:8080/display`

## Environment Variables

- `JUKEBOX_DATA_DIR` — Directory for `jukebox.db`, `cache/`, and optional `cookies.txt` (default: `../data` relative to `backend/`).
- `JUKEBOX_MPV_SOCKET` — Unix IPC socket path for `mpv` (default: `/tmp/jukebox-mpv.sock`).
- `JUKEBOX_FRONTEND_DIST` — Path to built `frontend/dist` (default: `../frontend/dist`).
- `JUKEBOX_CACHE_MAX_MB` — Max LRU audio cache size in MB (default: `500`).
- `JUKEBOX_PREFETCH_COUNT` — Number of upcoming queued tracks to pre-fetch (default: `2`).

## Troubleshooting

- **`mpv_connected: false`**: Verify `mpv` is installed (`which mpv`) and check `systemctl --user status jukebox -n 30`.
- **No sound / Bluetooth speaker not visible in PipeWire**: Confirm the service runs under `systemctl --user` (not `sudo systemctl`), `pipewire` and `wireplumber` are active, and `loginctl show-user "$USER" -p Linger` returns `Linger=yes`.
- **Audio stutter on Raspberry Pi 3B+**: 2.4 GHz Wi-Fi and built-in Bluetooth share one antenna on RPi 3B+. Switch to Ethernet, 5 GHz Wi-Fi, or an external USB Bluetooth adapter.
- **YouTube download errors / bot check**: Update `yt-dlp` from **Admin -> Settings -> Maintenance** or upload a Netscape-format `cookies.txt` there.
