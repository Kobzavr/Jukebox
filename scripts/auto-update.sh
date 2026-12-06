#!/usr/bin/env bash
set -euo pipefail

# Set GITHUB_REPO="owner/repo" in environment or /home/admin/jukebox/.env
REPO="${GITHUB_REPO:-}"
if [ -z "$REPO" ] && [ -f /home/admin/jukebox/.env ]; then
    set -a
    # shellcheck disable=SC1091
    source /home/admin/jukebox/.env
    set +a
    REPO="${GITHUB_REPO:-}"
fi

if [ -z "$REPO" ]; then
    echo "GITHUB_REPO is not set; skipping auto-update."
    exit 0
fi

STATE_FILE="/home/admin/jukebox/data/.release_sha"
API_URL="https://api.github.com/repos/${REPO}/releases/tags/latest"

RELEASE_JSON="$(curl -fsSL "$API_URL")"
TARGET_SHA="$(printf '%s' "$RELEASE_JSON" | python3 -c "import sys,json; print(json.load(sys.stdin).get('name',''))")"
ASSET_URL="$(printf '%s' "$RELEASE_JSON" | python3 -c "import sys,json; assets=json.load(sys.stdin).get('assets',[]); print(next((a['browser_download_url'] for a in assets if a['name']=='jukebox-bundle.tar.gz'), ''))")"

if [ -z "$ASSET_URL" ]; then
    echo "Bundle asset not found in release."
    exit 0
fi

OLD_SHA="$(cat "$STATE_FILE" 2>/dev/null || true)"
if [ "$TARGET_SHA" = "$OLD_SHA" ]; then
    exit 0
fi

echo "Updating Jukebox to $TARGET_SHA..."
TMP_TAR="/tmp/jukebox-bundle.tar.gz"
curl -fsSL "$ASSET_URL" -o "$TMP_TAR"
tar -xzf "$TMP_TAR" -C /home/admin/jukebox
rm -f "$TMP_TAR"

REQ_HASH="$(sha256sum /home/admin/jukebox/backend/requirements.txt | awk '{print $1}')"
OLD_REQ_HASH="$(cat /home/admin/jukebox/.venv/.req_hash 2>/dev/null || true)"
if [ "$REQ_HASH" != "$OLD_REQ_HASH" ]; then
    /home/admin/jukebox/.venv/bin/pip install --prefer-binary -r /home/admin/jukebox/backend/requirements.txt
    echo "$REQ_HASH" > /home/admin/jukebox/.venv/.req_hash
fi

cp /home/admin/jukebox/systemd/jukebox.service ~/.config/systemd/user/jukebox.service
systemctl --user daemon-reload
systemctl --user restart jukebox
mkdir -p /home/admin/jukebox/data
printf '%s' "$TARGET_SHA" > "$STATE_FILE"
echo "Update complete."
