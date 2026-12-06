import asyncio
from contextlib import asynccontextmanager
import json
import logging
import sys
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import yt_dlp

from . import auth
from .audio import AudioManager
from .bluetooth import BluetoothManager
from .cache import AudioCache
from .config import COOKIES_PATH, DATA_DIR, FRONTEND_DIST_DIR
from .db import init_db
from .player import MpvPlayer
from .qr import build_wifi_qr_payload, get_lan_ip, make_qr_svg
from .queue_service import QueueService
from .recommender import get_recommendations
from .search import search_tracks
from .settings_store import get_party_settings, is_quiet_hours_now, update_party_settings
from .ws import ConnectionManager


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jukebox.main")


player = MpvPlayer()
cache = AudioCache()
ws_manager = ConnectionManager()
queue_service = QueueService(player=player, cache=cache, ws=ws_manager)
bt_manager = BluetoothManager()
audio_manager = AudioManager()


@asynccontextmanager
async def lifespan(_: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    await init_db()
    await player.start()
    await queue_service.startup()
    try:
        yield
    finally:
        await queue_service.shutdown()
        await player.stop()


app = FastAPI(title="Jukebox Party Server", lifespan=lifespan)


class PasswordPayload(BaseModel):
    password: str = Field(..., min_length=4, max_length=128)


class AddQueuePayload(BaseModel):
    url: str | None = Field(default=None, max_length=1000)
    source: str | None = Field(default=None, max_length=32)
    track_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=300)
    artist: str | None = Field(default=None, max_length=300)
    duration_sec: int | None = Field(default=0, ge=0)
    thumbnail_url: str | None = Field(default="", max_length=1000)
    device_id: str = Field(default="anonymous", max_length=64)
    guest_name: str = Field(default="Гость", max_length=32)


class VotePayload(BaseModel):
    device_id: str = Field(default="anonymous", max_length=64)


class MovePayload(BaseModel):
    direction: str = Field(..., pattern="^(up|down)$")


class VolumePayload(BaseModel):
    volume: int = Field(..., ge=0, le=100)


class BluetoothMacPayload(BaseModel):
    mac: str = Field(..., min_length=11, max_length=32)


class AudioSinkPayload(BaseModel):
    sink_id: int = Field(..., ge=0)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "mpv_connected": player.connected,
    }


@app.get("/api/auth/me")
async def auth_me(request: Request):
    return {
        "needs_setup": await auth.needs_setup(),
        "is_admin": await auth.is_admin_request(request),
    }


@app.post("/api/setup")
async def setup_admin(payload: PasswordPayload, response: Response):
    try:
        await auth.setup_admin_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    token = await auth.create_session_token()
    auth.set_session_cookie(response, token)
    await queue_service.broadcast_state(needs_setup=False)
    return {"ok": True}


@app.post("/api/admin/login")
async def admin_login(payload: PasswordPayload, response: Response):
    if await auth.needs_setup():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Сначала настройте пароль администратора",
        )
    if not await auth.verify_admin_password(payload.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный пароль")
    token = await auth.create_session_token()
    auth.set_session_cookie(response, token)
    return {"ok": True}


@app.post("/api/admin/logout")
async def admin_logout(response: Response):
    auth.clear_session_cookie(response)
    return {"ok": True}


@app.get("/api/state")
async def get_state():
    return await queue_service.get_state(needs_setup=await auth.needs_setup())


@app.get("/api/search")
async def search(
    q: str = Query(..., min_length=1, max_length=200),
    source: str = Query(default="ytmusic", pattern="^(ytmusic|youtube|soundcloud)$"),
):
    try:
        items = await search_tracks(q, source=source, limit=15)
        return {"items": items}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Ошибка поиска: {exc}")


@app.post("/api/queue")
async def add_to_queue(payload: AddQueuePayload):
    if await auth.needs_setup():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Сервер ещё не настроен администратором",
        )
    track_meta = None
    if payload.track_id and payload.url and payload.title:
        track_meta = {
            "source": payload.source or "youtube",
            "track_id": payload.track_id,
            "url": payload.url,
            "title": payload.title,
            "artist": payload.artist or "Неизвестный исполнитель",
            "duration_sec": payload.duration_sec or 0,
            "thumbnail_url": payload.thumbnail_url or "",
        }
    return await queue_service.add_track(
        url=payload.url,
        track_meta=track_meta,
        device_id=payload.device_id,
        guest_name=payload.guest_name,
    )


@app.post("/api/queue/{item_id}/vote")
async def vote_track(item_id: int, payload: VotePayload):
    return await queue_service.toggle_vote(item_id, payload.device_id)


@app.get("/api/recommendations")
async def recommendations(refresh: bool = Query(default=False)):
    settings = await get_party_settings()
    seed_tracks = await queue_service.get_recent_tracks_for_recommendations(10)
    exclude_ids = await queue_service.get_active_track_ids()
    return await get_recommendations(
        seed_tracks=seed_tracks,
        exclude_track_ids=exclude_ids,
        settings=settings,
        limit=5,
        force_refresh=refresh,
    )


@app.get("/api/history")
async def get_history(limit: int = Query(default=100, ge=1, le=500)):
    items = await queue_service.get_history(limit=limit)
    return {"items": items}


@app.get("/api/history/export")
async def export_history(format: str = Query(default="txt", pattern="^(txt|json)$")):
    items = await queue_service.get_history(limit=500)
    if format == "json":
        return Response(
            content=json.dumps(items, ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="jukebox-history.json"'},
        )
    lines = [
        f"{idx + 1}. {item['artist']} — {item['title']} ({item['requested_by_name']})"
        for idx, item in enumerate(items)
    ]
    return PlainTextResponse(
        content="\n".join(lines) or "История пуста",
        headers={"Content-Disposition": 'attachment; filename="jukebox-history.txt"'},
    )


@app.get("/api/qr")
async def get_qr(request: Request):
    lan_ip = get_lan_ip()
    port = request.url.port or 8080
    guest_url = f"http://{lan_ip}:{port}/"
    guest_qr_svg = make_qr_svg(guest_url)

    settings = await get_party_settings()
    wifi_qr_svg = None
    if settings.wifi_ssid:
        wifi_payload = build_wifi_qr_payload(
            settings.wifi_ssid, settings.wifi_password, settings.wifi_security
        )
        wifi_qr_svg = make_qr_svg(wifi_payload)

    return {
        "guest_url": guest_url,
        "guest_qr_svg": guest_qr_svg,
        "wifi_ssid": settings.wifi_ssid,
        "wifi_qr_svg": wifi_qr_svg,
    }


@app.post("/api/player/volume")
async def guest_set_volume(payload: VolumePayload):
    settings = await get_party_settings()
    if not settings.guest_volume_control:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Управление громкостью для гостей отключено администратором",
        )
    target_volume = payload.volume
    if is_quiet_hours_now(settings):
        target_volume = min(target_volume, settings.quiet_hours_volume)
    volume = await queue_service.set_volume(target_volume)
    return {"ok": True, "volume": volume}


# --- Admin Player & Queue ---
@app.post("/api/admin/player/toggle-pause", dependencies=[Depends(auth.require_admin)])
async def toggle_pause():
    paused = await queue_service.toggle_pause()
    return {"ok": True, "paused": paused}


@app.post("/api/admin/player/skip", dependencies=[Depends(auth.require_admin)])
async def skip_track():
    await queue_service.skip()
    return {"ok": True}


@app.post("/api/admin/player/volume", dependencies=[Depends(auth.require_admin)])
async def set_volume(payload: VolumePayload):
    volume = await queue_service.set_volume(payload.volume)
    return {"ok": True, "volume": volume}


@app.post("/api/admin/queue/{item_id}/move", dependencies=[Depends(auth.require_admin)])
async def move_queue_item(item_id: int, payload: MovePayload):
    await queue_service.move_item(item_id, payload.direction)
    return {"ok": True}


@app.delete("/api/admin/queue/{item_id}", dependencies=[Depends(auth.require_admin)])
async def remove_queue_item(item_id: int):
    await queue_service.remove_item(item_id)
    return {"ok": True}


@app.post("/api/admin/queue/clear", dependencies=[Depends(auth.require_admin)])
async def clear_queue():
    await queue_service.clear_queue()
    return {"ok": True}


# --- Admin Settings ---
@app.get("/api/admin/settings", dependencies=[Depends(auth.require_admin)])
async def admin_get_settings():
    settings = await get_party_settings()
    return settings.to_admin_dict()


@app.put("/api/admin/settings", dependencies=[Depends(auth.require_admin)])
async def admin_update_settings(patch: dict[str, Any]):
    updated = await update_party_settings(patch)
    queue_service.reset_quiet_hours_trigger()
    await queue_service.check_quiet_hours()
    await queue_service.broadcast_state(needs_setup=await auth.needs_setup())
    return updated.to_admin_dict()


# --- Admin Bluetooth & Audio ---
@app.get("/api/admin/bluetooth/devices", dependencies=[Depends(auth.require_admin)])
async def bt_list_devices():
    devices = await bt_manager.list_devices()
    return {"scanning": bt_manager.is_scanning, "devices": devices}


@app.post("/api/admin/bluetooth/scan", dependencies=[Depends(auth.require_admin)])
async def bt_scan():
    started = await bt_manager.start_scan(duration_sec=12)
    return {"ok": True, "started": started, "scanning": bt_manager.is_scanning}


@app.post("/api/admin/bluetooth/connect", dependencies=[Depends(auth.require_admin)])
async def bt_connect(payload: BluetoothMacPayload):
    try:
        device = await bt_manager.connect_device(payload.mac)
        return {"ok": True, "device": device}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@app.post("/api/admin/bluetooth/disconnect", dependencies=[Depends(auth.require_admin)])
async def bt_disconnect(payload: BluetoothMacPayload):
    try:
        device = await bt_manager.disconnect_device(payload.mac)
        return {"ok": True, "device": device}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@app.get("/api/admin/audio/sinks", dependencies=[Depends(auth.require_admin)])
async def audio_list_sinks():
    try:
        return {"sinks": await audio_manager.list_sinks()}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@app.post("/api/admin/audio/sink", dependencies=[Depends(auth.require_admin)])
async def audio_set_sink(payload: AudioSinkPayload):
    try:
        await audio_manager.set_default_sink(payload.sink_id)
        return {"ok": True, "sinks": await audio_manager.list_sinks()}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


# --- Admin Maintenance ---
@app.get("/api/admin/maintenance/status", dependencies=[Depends(auth.require_admin)])
async def maintenance_status():
    return {
        "ytdlp_version": yt_dlp.version.__version__,
        "cookies_present": COOKIES_PATH.is_file(),
    }


@app.post("/api/admin/maintenance/update-ytdlp", dependencies=[Depends(auth.require_admin)])
async def maintenance_update_ytdlp():
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "yt-dlp",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=120.0)
    output_text = out.decode(errors="ignore")
    if proc.returncode != 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ошибка обновления yt-dlp: {output_text[-400:]}",
        )
    return {"ok": True, "output": output_text.strip().splitlines()[-1] if output_text.strip() else "Updated"}


@app.post("/api/admin/maintenance/cookies", dependencies=[Depends(auth.require_admin)])
async def maintenance_upload_cookies(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Файл слишком большой (макс. 2 МБ)")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COOKIES_PATH.write_bytes(content)
    return {"ok": True, "cookies_present": True}


@app.delete("/api/admin/maintenance/cookies", dependencies=[Depends(auth.require_admin)])
async def maintenance_delete_cookies():
    COOKIES_PATH.unlink(missing_ok=True)
    return {"ok": True, "cookies_present": False}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        state = await queue_service.get_state(needs_setup=await auth.needs_setup())
        await websocket.send_json({"type": "state_update", "data": state})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)


if (FRONTEND_DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="assets")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    if full_path.startswith("api/") or full_path == "api" or full_path == "ws":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"message": "Frontend is not built yet. Run npm run build in frontend/."}
