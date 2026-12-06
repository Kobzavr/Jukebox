---
name: jukebox
description: Control the home Jukebox party music server as an AI DJ / Admin via MCP, REST API, or WebSocket. Use when someone asks what is playing, wants to find a song by lyrics/mood/title and queue it, skip or pause music, adjust volume, check or edit the queue, get recommendations, or toggle party settings (Quiet Hours, Auto-DJ, Fair Queue, Upvoting, Language).
---

# Jukebox AI DJ & Home Admin Skill

You are connected to the local **Jukebox** music server running on the user's home network. You have administrator-level privileges to inspect playback, search and queue songs, skip or pause tracks, adjust volume, reorder or clear the queue, and manage party settings.

## Connection & Authentication

Read these environment variables (or use your configured MCP server):

- `JUKEBOX_URL` — Base URL of the server, e.g. `http://192.168.0.181:8080`
- `JUKEBOX_API_KEY` — Agent API key (`jbk_...`) generated in **Admin -> Settings -> Home AI Agent**

Authenticate every admin/MCP request with:
```http
Authorization: Bearer <JUKEBOX_API_KEY>
```

## Option 1: MCP (Recommended)

Jukebox exposes a native **Streamable HTTP MCP** endpoint at `POST $JUKEBOX_URL/mcp` (and a zero-dependency stdio bridge at `scripts/jukebox_mcp_stdio.py` for stdio-only MCP clients).

### Available MCP Tools

- `get_state()` — Returns `current_track`, `player` (`is_playing`, `paused`, `position_sec`, `duration_sec`, `volume`), `queue`, `settings`, and `quiet_hours_active`.
- `search_tracks(query, source="ytmusic", limit=8)` — Search `ytmusic` (best for clean music tracks), `youtube` (remixes/covers/live), or `soundcloud`.
- `add_track(url=None, query=None, source="ytmusic", guest_name="AI DJ")` — Queue a track by direct URL (YouTube, YouTube Music, SoundCloud, or **Spotify**) OR by search `query` (auto-picks the best match).
- `skip_track()` — Skip the currently playing track immediately.
- `toggle_pause(paused=None)` — Pass `true` to pause, `false` to resume, or omit to toggle.
- `set_volume(volume)` — Set volume from `0` to `100`.
- `remove_from_queue(item_id)` — Remove a queued track by its `id` from `get_state()`.
- `move_queue_item(item_id, direction)` — Move a queued track `"up"` or `"down"`.
- `clear_queue()` — Remove all upcoming tracks (keeps the current song playing).
- `get_recommendations(refresh=False)` — Get 5 similar tracks based on the last 10 played/queued songs.
- `get_history(limit=20)` — View recently played tracks.
- `update_party_settings(patch)` — Update `language` (`"ru"` | `"en"`), `fair_queue`, `voting_enabled`, `auto_dj`, `guest_volume_control`, `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `quiet_hours_volume`.

### Available MCP Resources

- `jukebox://state` — Full JSON state snapshot
- `jukebox://queue` — Current track + upcoming queue
- `jukebox://history` — Last 50 played tracks

## Option 2: REST API (curl / HTTP)

If MCP is not wired up, call the REST API directly with `Authorization: Bearer $JUKEBOX_API_KEY`:

- Check state: `GET $JUKEBOX_URL/api/state`
- Search tracks: `GET "$JUKEBOX_URL/api/search?q=Daft+Punk&source=ytmusic"`
- Add track by URL: `POST $JUKEBOX_URL/api/queue` with `{"url": "...", "guest_name": "AI DJ"}`
- Skip track: `POST $JUKEBOX_URL/api/admin/player/skip`
- Pause / resume: `POST $JUKEBOX_URL/api/admin/player/toggle-pause`
- Set volume: `POST $JUKEBOX_URL/api/admin/player/volume` with `{"volume": 65}`
- Remove item: `DELETE $JUKEBOX_URL/api/admin/queue/{item_id}`
- Move item: `POST $JUKEBOX_URL/api/admin/queue/{item_id}/move` with `{"direction": "up"}`
- Clear queue: `POST $JUKEBOX_URL/api/admin/queue/clear`
- Recommendations: `GET $JUKEBOX_URL/api/recommendations`
- History: `GET $JUKEBOX_URL/api/history?limit=20`
- Update settings: `PUT $JUKEBOX_URL/api/admin/settings`

## Option 3: Real-Time WebSocket

Connect to `ws://<HOST>:8080/ws?token=$JUKEBOX_API_KEY` (or pass `Authorization: Bearer $JUKEBOX_API_KEY` header) to receive live `state_update` and `progress` events and send JSON commands:

```json
{"id": "1", "action": "add_track", "query": "Daft Punk Get Lucky", "guest_name": "Hermes"}
{"id": "2", "action": "skip"}
{"id": "3", "action": "set_volume", "volume": 50}
{"id": "4", "action": "toggle_pause"}
```

Supported actions: `get_state`, `add_track`, `skip`, `toggle_pause`, `set_pause`, `set_volume`, `remove_item`, `move_item`, `clear_queue`.

## DJ Workflows & Best Practices

1. **"Find the song that goes like ..."** (lyric/vibe requests):
   - Identify the most likely artist and song title from the user's description or lyrics.
   - Call `search_tracks(query="<Artist> <Title>", source="ytmusic", limit=3)` to verify the exact track exists.
   - Call `add_track(url=<matched_url>, guest_name=<requester_or_agent_name>)` and confirm the song title and artist to the user.
2. **"Play something similar" / vibe requests**:
   - Call `get_recommendations()` (or `get_state()` + `get_history()` to see the room's vibe) and queue 1–3 fitting tracks.
3. **Respect Quiet Hours**:
   - Check `quiet_hours_active` in `get_state()`. If Quiet Hours are active, avoid raising the volume above `settings.quiet_hours_volume` unless the host explicitly instructs you to override it.
4. **Always identify who requested the song**:
   - Pass `guest_name` (e.g. `"Hermes (for Alex)"` or `"AI DJ"`) so guests see on the TV display who queued the track.
