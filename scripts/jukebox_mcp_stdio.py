#!/usr/bin/env python3
"""
Lightweight stdio-to-HTTP MCP bridge for Jukebox.
Uses only Python standard library so it works anywhere without extra installs.

Usage:
  JUKEBOX_URL=http://192.168.0.181:8080 JUKEBOX_API_KEY=jbk_... python3 scripts/jukebox_mcp_stdio.py
"""
import json
import os
import sys
import urllib.error
import urllib.request


BASE_URL = os.environ.get("JUKEBOX_URL", "http://127.0.0.1:8080").rstrip("/")
API_KEY = os.environ.get("JUKEBOX_API_KEY", "").strip()
ENDPOINT = f"{BASE_URL}/mcp"


def forward_request(raw_line: str) -> str | None:
    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    req = urllib.request.Request(
        ENDPOINT,
        data=raw_line.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status == 202:
                return None
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        try:
            parsed = json.loads(raw_line)
            req_id = parsed.get("id")
        except Exception:
            req_id = None
        return json.dumps(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"HTTP {exc.code}: {body}"},
            }
        )
    except Exception as exc:
        try:
            parsed = json.loads(raw_line)
            req_id = parsed.get("id")
        except Exception:
            req_id = None
        return json.dumps(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }
        )


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        reply = forward_request(line)
        if reply:
            sys.stdout.write(reply + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
