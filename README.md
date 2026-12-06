# Jukebox

A lightweight, self-hosted party music server designed for Raspberry Pi (from **Raspberry Pi 3B+** with 1 GB RAM to **Raspberry Pi 5**) and any modern Linux host.

Guests scan a QR code on your local network, search for songs across **YouTube Music**, **YouTube**, and **SoundCloud** (or paste **Spotify**, YouTube, and SoundCloud links), upvote tracks, and watch the live queue update in real time while your host streams ad-free audio to a Bluetooth speaker or wired output.

## Features

- **Mobile-first Guest UI (`/`)**: Dynamic blurred cover-art backdrop, live Now Playing progress, multi-source search with thumbnails, recommendations, upvoting, and party history export (`.txt` / `.json`).
- **Admin Control Panel (`/admin`)**: Password-protected (Argon2id hash), playback controls (Play/Pause, Skip, smooth volume slider), queue reordering/removal, Bluetooth speaker pairing & PipeWire output switching, QR code generator (Jukebox + Guest Wi-Fi), `yt-dlp` updater, and optional YouTube `cookies.txt` upload.
- **TV / Projector Display Mode (`/display`)**: Full-screen ambient layout with large cover art, progress bar, upcoming tracks, and a large scannable QR code.
- **Party Toggles**:
  - **Fair Queue**: Round-robin interleaving so no single guest monopolizes the playlist.
  - **Upvoting**: Guests can upvote queued tracks to move them up.
  - **Guest Volume Control**: Optional toggle allowing guests to adjust playback volume.
  - **Quiet Hours (Night Mode)**: Automatically lowers volume to a chosen cap (e.g. 20% after 21:00) and caps guest volume during quiet hours.
  - **Auto-DJ**: Keeps the music playing automatically when the queue runs empty.
  - **Language Switcher (`RU` / `EN`)**: Admin selects the interface language globally for all guests and displays.
  - **Anti-Spam Limits**: Max queued tracks per guest, max track duration, and repeat cooldown.
- **AI Recommendations + Free Fallback**: Uses any OpenAI-compatible endpoint (cloud or local Ollama/LM Studio) with YouTube Music validation to avoid hallucinations, or falls back to free YouTube Music Radio automatically.
- **Optimized for Low-RAM Hardware**: Headless `mpv` IPC playback, SQLite WAL queue with concurrency locks, and a 500 MB LRU audio pre-fetch cache (~250–280 MB total system RAM on Raspberry Pi 3B+).

## System Requirements

- **OS**: Any modern Linux distribution (Debian 12/13, Raspberry Pi OS Bookworm/Trixie, Ubuntu 22.04+, Fedora, Arch).
  - *Note*: Bluetooth speaker management (`bluetoothctl`) and audio output switching (`wpctl`) require **BlueZ** and **PipeWire / WirePlumber** on Linux. Core playback and web UI also run on other Unix hosts where `mpv` and `ffmpeg` are available.
- **Python**: 3.11+ (tested on Python 3.13)
- **Package Manager**: [`uv`](https://docs.astral.sh/uv/)
- **System Packages**: `mpv`, `ffmpeg`, `git`, `bluez`, `pipewire`, `wireplumber`
- **Node.js 20+**: Only needed once to build the static frontend (on Raspberry Pi 3B+, building the frontend on a separate PC is recommended to avoid high RAM usage).

## Installation

*Deploying with an AI coding agent?* Point your agent to [`AGENTS.md`](AGENTS.md) for a step-by-step automated setup and verification playbook.

### 1. Install system packages (Debian / Ubuntu / Raspberry Pi OS)

```bash
sudo apt update
sudo apt install -y git mpv ffmpeg bluez pipewire wireplumber
```

Install `uv` if you do not have it yet:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Clone the repository

```bash
git clone https://github.com/Kobzavr/Jukebox.git
cd Jukebox
```

### 3. Install Python dependencies with `uv`

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r backend/requirements.txt
```

### 4. Build the frontend

```bash
cd frontend
npm ci
npm run build
cd ..
```

*Tip for Raspberry Pi 3B+ (1 GB RAM)*: You can run `npm ci && npm run build` on your PC and copy `frontend/dist` to the Pi (or use `deploy.ps1` on Windows).

## Running the Server

### Quick manual run

```bash
cd backend
JUKEBOX_DATA_DIR=../data ../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1
```

### Run as a background `systemd --user` service (recommended on Linux)

Running Jukebox as a **user** systemd service ensures direct access to PipeWire and Bluetooth A2DP audio sinks.

1. Enable lingering so your user session (PipeWire + Jukebox) starts at boot without an active SSH login:

```bash
sudo loginctl enable-linger "$USER"
```

2. Copy and adjust `systemd/jukebox.service` (update `/home/admin/jukebox` paths if your username or directory differs):

```bash
mkdir -p ~/.config/systemd/user
cp systemd/jukebox.service ~/.config/systemd/user/jukebox.service
systemctl --user daemon-reload
systemctl --user enable --now jukebox
```

3. Check status and logs:

```bash
systemctl --user status jukebox
```

## First-Time Setup

1. Open `http://<YOUR_HOST_IP>:8080/setup` in a browser on your local network.
2. Create an administrator password (stored locally as an Argon2id hash in `data/jukebox.db`).
3. You will be redirected to `/admin`:
   - **BT / Audio tab**: Put your Bluetooth speaker in pairing mode, click **Scan**, connect it, and verify the active PipeWire audio output.
   - **Settings tab**: Choose the global language (`RU` / `EN`), toggle party features (Fair Queue, Upvoting, Auto-DJ, Guest Volume, Quiet Hours), and optionally configure AI recommendations or Wi-Fi QR credentials.
   - **QR / TV tab**: Share the QR code with your guests or open `/display` on a TV/projector.
4. Guests open `http://<YOUR_HOST_IP>:8080/` (via QR code) and start queuing music.

## Home AI Agent Integration (MCP, REST API & WebSocket)

Jukebox can be controlled by a home AI agent (such as Hermes, Claude, Antigravity, or any MCP client) with administrator-level DJ permissions:

1. Generate an API key in **Admin -> Settings -> Home AI Agent**.
2. Give your agent [`SKILL.md`](SKILL.md) and set `JUKEBOX_URL` and `JUKEBOX_API_KEY`.
3. Connect via:
   - **MCP (Streamable HTTP)**: `POST http://<YOUR_HOST_IP>:8080/mcp` with `Authorization: Bearer <API_KEY>` (or use `scripts/jukebox_mcp_stdio.py` for stdio-only MCP clients).
   - **REST API**: Any `/api/admin/*` endpoint accepts `Authorization: Bearer <API_KEY>`.
   - **WebSocket**: `ws://<YOUR_HOST_IP>:8080/ws?token=<API_KEY>` for real-time state updates and JSON control actions.

## Tips for Raspberry Pi 3B+

- Prefer **Ethernet** or **5 GHz Wi-Fi** instead of 2.4 GHz Wi-Fi, since the RPi 3B+ shares one radio antenna between 2.4 GHz Wi-Fi and Bluetooth.
- If YouTube ever prompts for bot verification on your network IP, export a Netscape-format `cookies.txt` from a browser and upload it in **Admin -> Settings -> Maintenance**.

## License

This project is licensed under the [MIT License](LICENSE).
