import json
from typing import Any

from . import auth
from .queue_service import QueueService
from .recommender import get_recommendations
from .search import search_tracks
from .settings_store import get_party_settings, update_party_settings


MCP_PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "jukebox-mcp", "version": "1.0.0"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_state",
        "description": "Get current Jukebox state: now playing track, playback progress, volume, full queue, active party settings, and Quiet Hours status.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "search_tracks",
        "description": "Search for songs on YouTube Music, YouTube, or SoundCloud. Returns tracks with track_id, url, title, artist, duration_sec, and thumbnail_url.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Song name, artist, or keywords"},
                "source": {
                    "type": "string",
                    "enum": ["ytmusic", "youtube", "soundcloud"],
                    "default": "ytmusic",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 15, "default": 8},
            },
            "required": ["query"],
        },
    },
    {
        "name": "add_track",
        "description": "Add a track to the Jukebox queue by URL (YouTube, YouTube Music, SoundCloud, or Spotify) OR by search query (automatically picks the top match).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Direct track URL (YouTube, Spotify, or SoundCloud)"},
                "query": {"type": "string", "description": "Search query if URL is not provided (e.g. 'Daft Punk Get Lucky')"},
                "source": {
                    "type": "string",
                    "enum": ["ytmusic", "youtube", "soundcloud"],
                    "default": "ytmusic",
                },
                "guest_name": {
                    "type": "string",
                    "description": "Display name of requester shown in the UI",
                    "default": "AI DJ",
                },
            },
        },
    },
    {
        "name": "skip_track",
        "description": "Skip the currently playing track and immediately start the next track in the queue.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "toggle_pause",
        "description": "Pause, resume, or toggle playback. Pass paused=true to pause, paused=false to resume, or omit to toggle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paused": {"type": "boolean", "description": "Explicit pause state (optional)"},
            },
        },
    },
    {
        "name": "set_volume",
        "description": "Set playback volume (0 to 100).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "volume": {"type": "integer", "minimum": 0, "maximum": 100},
            },
            "required": ["volume"],
        },
    },
    {
        "name": "remove_from_queue",
        "description": "Remove a specific track from the queue by its queue item ID (from get_state).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer"},
            },
            "required": ["item_id"],
        },
    },
    {
        "name": "move_queue_item",
        "description": "Move a queued track up or down in the queue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer"},
                "direction": {"type": "string", "enum": ["up", "down"]},
            },
            "required": ["item_id", "direction"],
        },
    },
    {
        "name": "clear_queue",
        "description": "Clear all upcoming tracks from the queue (keeps the currently playing track).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_recommendations",
        "description": "Get 5 recommended tracks based on the last 10 songs played or queued.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "refresh": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "get_history",
        "description": "Get recently played tracks from the party history.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "update_party_settings",
        "description": "Update Jukebox party settings (language, fair_queue, voting_enabled, auto_dj, guest_volume_control, quiet_hours_enabled, quiet_hours_start, quiet_hours_end, quiet_hours_volume).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "language": {"type": "string", "enum": ["ru", "en"]},
                "fair_queue": {"type": "boolean"},
                "voting_enabled": {"type": "boolean"},
                "auto_dj": {"type": "boolean"},
                "guest_volume_control": {"type": "boolean"},
                "quiet_hours_enabled": {"type": "boolean"},
                "quiet_hours_start": {"type": "string", "description": "HH:MM (24h)"},
                "quiet_hours_end": {"type": "string", "description": "HH:MM (24h)"},
                "quiet_hours_volume": {"type": "integer", "minimum": 0, "maximum": 100},
            },
        },
    },
]

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "jukebox://state",
        "name": "Jukebox State",
        "description": "Current track, player status, queue, and party settings",
        "mimeType": "application/json",
    },
    {
        "uri": "jukebox://queue",
        "name": "Jukebox Queue",
        "description": "Upcoming tracks currently waiting in the queue",
        "mimeType": "application/json",
    },
    {
        "uri": "jukebox://history",
        "name": "Jukebox History",
        "description": "Last 50 played tracks",
        "mimeType": "application/json",
    },
]


def _ok(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


async def _call_tool(
    name: str, args: dict[str, Any], queue_service: QueueService
) -> dict[str, Any]:
    if name == "get_state":
        return await queue_service.get_state(needs_setup=await auth.needs_setup())

    if name == "search_tracks":
        q = str(args.get("query") or "").strip()
        if not q:
            raise ValueError("query is required")
        source = str(args.get("source") or "ytmusic")
        limit = max(1, min(15, int(args.get("limit") or 8)))
        return {"items": await search_tracks(q, source=source, limit=limit)}

    if name == "add_track":
        url = args.get("url")
        query = args.get("query")
        source = str(args.get("source") or "ytmusic")
        guest_name = str(args.get("guest_name") or "AI DJ")
        if url:
            return await queue_service.add_track(
                url=str(url), device_id="agent_mcp", guest_name=guest_name
            )
        if query:
            matches = await search_tracks(str(query), source=source, limit=1)
            if not matches:
                raise ValueError(f"No tracks found for query: {query}")
            return await queue_service.add_track(
                track_meta=matches[0], device_id="agent_mcp", guest_name=guest_name
            )
        raise ValueError("Provide either 'url' or 'query'")

    if name == "skip_track":
        await queue_service.skip()
        return {"ok": True}

    if name == "toggle_pause":
        if "paused" in args and args["paused"] is not None:
            paused = await queue_service.player.set_pause(bool(args["paused"]))
            await queue_service.broadcast_state()
        else:
            paused = await queue_service.toggle_pause()
        return {"ok": True, "paused": paused}

    if name == "set_volume":
        vol = int(args["volume"])
        new_vol = await queue_service.set_volume(vol)
        return {"ok": True, "volume": new_vol}

    if name == "remove_from_queue":
        await queue_service.remove_item(int(args["item_id"]))
        return {"ok": True}

    if name == "move_queue_item":
        direction = str(args.get("direction") or "")
        if direction not in ("up", "down"):
            raise ValueError("direction must be 'up' or 'down'")
        await queue_service.move_item(int(args["item_id"]), direction)
        return {"ok": True}

    if name == "clear_queue":
        await queue_service.clear_queue()
        return {"ok": True}

    if name == "get_recommendations":
        settings = await get_party_settings()
        seed_tracks = await queue_service.get_recent_tracks_for_recommendations(10)
        exclude_ids = await queue_service.get_active_track_ids()
        return await get_recommendations(
            seed_tracks=seed_tracks,
            exclude_track_ids=exclude_ids,
            settings=settings,
            limit=5,
            force_refresh=bool(args.get("refresh", False)),
        )

    if name == "get_history":
        limit = max(1, min(100, int(args.get("limit") or 20)))
        return {"items": await queue_service.get_history(limit=limit)}

    if name == "update_party_settings":
        allowed = {
            "language",
            "fair_queue",
            "voting_enabled",
            "auto_dj",
            "guest_volume_control",
            "quiet_hours_enabled",
            "quiet_hours_start",
            "quiet_hours_end",
            "quiet_hours_volume",
        }
        patch = {k: v for k, v in args.items() if k in allowed}
        updated = await update_party_settings(patch)
        queue_service.reset_quiet_hours_trigger()
        await queue_service.check_quiet_hours()
        await queue_service.broadcast_state(needs_setup=await auth.needs_setup())
        return updated.to_public_dict()

    raise KeyError(f"Unknown tool: {name}")


async def handle_mcp_request(
    payload: dict[str, Any], queue_service: QueueService
) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
        return _err(None, -32600, "Invalid JSON-RPC 2.0 request")

    method = payload.get("method")
    req_id = payload.get("id")
    params = payload.get("params") or {}

    # Notifications have no id and require no JSON-RPC response body
    if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return _ok(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": SERVER_INFO,
            },
        )

    if method == "ping":
        return _ok(req_id, {})

    if method == "tools/list":
        return _ok(req_id, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return _err(req_id, -32602, "Tool arguments must be an object")
        try:
            result = await _call_tool(tool_name, tool_args, queue_service)
            return _ok(
                req_id,
                {
                    "content": [
                        {"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}
                    ],
                    "isError": False,
                },
            )
        except KeyError as exc:
            return _err(req_id, -32601, str(exc))
        except Exception as exc:
            detail = getattr(exc, "detail", str(exc))
            return _ok(
                req_id,
                {
                    "content": [{"type": "text", "text": f"Error: {detail}"}],
                    "isError": True,
                },
            )

    if method == "resources/list":
        return _ok(req_id, {"resources": RESOURCES})

    if method == "resources/read":
        uri = str(params.get("uri") or "")
        if uri == "jukebox://state":
            data = await queue_service.get_state(needs_setup=await auth.needs_setup())
        elif uri == "jukebox://queue":
            state = await queue_service.get_state(needs_setup=await auth.needs_setup())
            data = {"current_track": state["current_track"], "queue": state["queue"]}
        elif uri == "jukebox://history":
            data = {"items": await queue_service.get_history(limit=50)}
        else:
            return _err(req_id, -32602, f"Unknown resource URI: {uri}")
        return _ok(
            req_id,
            {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(data, ensure_ascii=False, indent=2),
                    }
                ]
            },
        )

    return _err(req_id, -32601, f"Method not found: {method}")
