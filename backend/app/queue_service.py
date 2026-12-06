import asyncio
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from fastapi import HTTPException, status

from .cache import AudioCache
from .config import PREFETCH_COUNT
from .db import get_db
from .player import MpvPlayer
from .recommender import get_recommendations
from .search import is_spotify_url, resolve_spotify_url
from .settings_store import PartySettings, get_party_settings, is_quiet_hours_now
from .ws import ConnectionManager


logger = logging.getLogger("jukebox.queue")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source": row["source"],
        "track_id": row["track_id"],
        "url": row["url"],
        "title": row["title"],
        "artist": row["artist"],
        "duration_sec": row["duration_sec"],
        "thumbnail_url": row["thumbnail_url"],
        "requested_by_device_id": row["requested_by_device_id"],
        "requested_by_name": row["requested_by_name"],
        "status": row["status"],
        "position": row["position"],
        "votes_count": row["votes_count"],
        "created_at": row["created_at"],
    }


def _sort_queue_dicts(items: list[dict[str, Any]], settings: PartySettings) -> list[dict[str, Any]]:
    if settings.voting_enabled:
        ordered = sorted(items, key=lambda x: (-x["votes_count"], x["position"], x["id"]))
    else:
        ordered = sorted(items, key=lambda x: (x["position"], x["id"]))

    if not settings.fair_queue or len(ordered) <= 1:
        return ordered

    buckets: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    guest_order: list[str] = []
    for item in ordered:
        key = item["requested_by_device_id"] or f"anon_{item['id']}"
        if key not in buckets:
            guest_order.append(key)
        buckets[key].append(item)

    result: list[dict[str, Any]] = []
    while guest_order:
        next_round: list[str] = []
        for key in guest_order:
            q = buckets[key]
            if q:
                result.append(q.popleft())
            if q:
                next_round.append(key)
        guest_order = next_round
    return result


class QueueService:
    """Coordinates SQLite queue, Fair Queue, Upvotes, Auto-DJ, pre-fetch, and mpv."""

    def __init__(self, player: MpvPlayer, cache: AudioCache, ws: ConnectionManager) -> None:
        self.player = player
        self.cache = cache
        self.ws = ws
        self._queue_lock = asyncio.Lock()
        self._play_lock = asyncio.Lock()
        self._progress_task: asyncio.Task[None] | None = None
        self._prefetch_tasks: set[asyncio.Task[None]] = set()
        self._quiet_window_applied = False
        self.player.set_on_track_finished(self._handle_track_finished)

    async def startup(self) -> None:
        self.cache.ensure_dir()
        async with self._queue_lock:
            async with get_db() as db:
                await db.execute("BEGIN IMMEDIATE")
                await db.execute(
                    "UPDATE queue_items SET status = 'queued' WHERE status IN ('playing', 'downloading')"
                )
                await db.commit()
        self._progress_task = asyncio.create_task(self._progress_loop())
        await self.check_quiet_hours()
        await self.play_next_if_idle()

    async def shutdown(self) -> None:
        if self._progress_task:
            self._progress_task.cancel()
            try:
                await self._progress_task
            except asyncio.CancelledError:
                pass
            self._progress_task = None
        for task in list(self._prefetch_tasks):
            task.cancel()

    async def get_state(self, needs_setup: bool) -> dict[str, Any]:
        settings = await get_party_settings()
        async with get_db() as db:
            async with db.execute(
                "SELECT * FROM queue_items WHERE status = 'playing' ORDER BY id ASC LIMIT 1"
            ) as cur:
                current_row = await cur.fetchone()
            async with db.execute(
                "SELECT * FROM queue_items WHERE status IN ('queued', 'downloading', 'ready') ORDER BY position ASC, id ASC"
            ) as cur:
                queue_rows = await cur.fetchall()
            async with db.execute("SELECT COUNT(*) AS cnt FROM play_history") as cur:
                hist_row = await cur.fetchone()

        sorted_queue = _sort_queue_dicts([_row_to_dict(r) for r in queue_rows], settings)
        player_status = await self.player.get_status()
        return {
            "needs_setup": needs_setup,
            "current_track": _row_to_dict(current_row) if current_row else None,
            "queue": sorted_queue,
            "player": player_status,
            "history_count": hist_row["cnt"] if hist_row else 0,
            "settings": settings.to_public_dict(),
            "quiet_hours_active": is_quiet_hours_now(settings),
        }

    async def broadcast_state(self, needs_setup: bool = False) -> None:
        state = await self.get_state(needs_setup=needs_setup)
        await self.ws.broadcast("state_update", state)

    async def add_track(
        self,
        *,
        url: str | None = None,
        track_meta: dict[str, Any] | None = None,
        device_id: str = "anonymous",
        guest_name: str = "Гость",
    ) -> dict[str, Any]:
        settings = await get_party_settings()
        clean_name = (guest_name or "Гость").strip()[:32] or "Гость"
        clean_device = (device_id or "anonymous").strip()[:64] or "anonymous"

        if track_meta and track_meta.get("track_id") and track_meta.get("url"):
            meta = {
                "source": str(track_meta.get("source") or "youtube"),
                "track_id": str(track_meta["track_id"]),
                "url": str(track_meta["url"]),
                "title": str(track_meta.get("title") or "Без названия").strip(),
                "artist": str(track_meta.get("artist") or "Неизвестный исполнитель").strip(),
                "duration_sec": int(track_meta.get("duration_sec") or 0),
                "thumbnail_url": str(track_meta.get("thumbnail_url") or ""),
            }
        else:
            clean_url = (url or "").strip()
            if not clean_url:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Введите ссылку или выберите трек")
            try:
                if is_spotify_url(clean_url):
                    meta = await resolve_spotify_url(clean_url)
                else:
                    meta = await self.cache.extract_metadata(clean_url)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Не удалось распознать трек: {exc}",
                )

        if settings.max_duration_sec > 0 and meta["duration_sec"] > settings.max_duration_sec:
            max_min = settings.max_duration_sec // 60
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Трек слишком длинный (лимит {max_min} мин)",
            )

        upvoted_existing: dict[str, Any] | None = None
        created_item: dict[str, Any] | None = None

        async with self._queue_lock:
            async with get_db() as db:
                await db.execute("BEGIN IMMEDIATE")

                async with db.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE source = ? AND track_id = ? AND status IN ('queued', 'downloading', 'ready', 'playing')
                    LIMIT 1
                    """,
                    (meta["source"], meta["track_id"]),
                ) as cur:
                    dup = await cur.fetchone()

                if dup:
                    if settings.voting_enabled and dup["status"] != "playing":
                        async with db.execute(
                            "SELECT 1 FROM votes WHERE queue_item_id = ? AND device_id = ?",
                            (dup["id"], clean_device),
                        ) as vcur:
                            already_voted = await vcur.fetchone()
                        if not already_voted:
                            await db.execute(
                                "INSERT INTO votes (queue_item_id, device_id) VALUES (?, ?)",
                                (dup["id"], clean_device),
                            )
                            await db.execute(
                                "UPDATE queue_items SET votes_count = votes_count + 1 WHERE id = ?",
                                (dup["id"],),
                            )
                            await db.commit()
                            async with db.execute(
                                "SELECT * FROM queue_items WHERE id = ?", (dup["id"],)
                            ) as c2:
                                upvoted_existing = _row_to_dict(await c2.fetchone())
                        else:
                            await db.rollback()
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail="Этот трек уже в очереди (вы уже голосовали)",
                            )
                    else:
                        await db.rollback()
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Этот трек уже есть в очереди",
                        )
                else:
                    if settings.repeat_cooldown_min > 0:
                        cutoff = (
                            datetime.now(timezone.utc)
                            - timedelta(minutes=settings.repeat_cooldown_min)
                        ).isoformat()
                        async with db.execute(
                            """
                            SELECT id FROM play_history
                            WHERE source = ? AND track_id = ? AND played_at >= ?
                            LIMIT 1
                            """,
                            (meta["source"], meta["track_id"], cutoff),
                        ) as hcur:
                            recently_played = await hcur.fetchone()
                        if recently_played:
                            await db.rollback()
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail=f"Этот трек недавно играл (лимит повторов {settings.repeat_cooldown_min} мин)",
                            )

                    if settings.max_tracks_per_guest > 0:
                        async with db.execute(
                            """
                            SELECT COUNT(*) AS cnt FROM queue_items
                            WHERE requested_by_device_id = ? AND status IN ('queued', 'downloading', 'ready')
                            """,
                            (clean_device,),
                        ) as gcur:
                            cnt_row = await gcur.fetchone()
                        if cnt_row and int(cnt_row["cnt"]) >= settings.max_tracks_per_guest:
                            await db.rollback()
                            raise HTTPException(
                                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail=f"Достигнут лимит треков в очереди ({settings.max_tracks_per_guest}) на одного гостя",
                            )

                    async with db.execute(
                        "SELECT COALESCE(MAX(position), 0) AS max_pos FROM queue_items"
                    ) as cur:
                        row = await cur.fetchone()
                        next_pos = int(row["max_pos"]) + 1

                    cur = await db.execute(
                        """
                        INSERT INTO queue_items (
                            source, track_id, url, title, artist, duration_sec, thumbnail_url,
                            requested_by_device_id, requested_by_name, status, position, votes_count, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, 0, ?)
                        """,
                        (
                            meta["source"],
                            meta["track_id"],
                            meta["url"],
                            meta["title"],
                            meta["artist"],
                            meta["duration_sec"],
                            meta["thumbnail_url"],
                            clean_device,
                            clean_name,
                            next_pos,
                            _now_iso(),
                        ),
                    )
                    item_id = cur.lastrowid
                    await db.commit()

                    async with db.execute("SELECT * FROM queue_items WHERE id = ?", (item_id,)) as c2:
                        created_item = _row_to_dict(await c2.fetchone())

        await self.broadcast_state()
        if upvoted_existing:
            return {
                "ok": True,
                "upvoted": True,
                "item": upvoted_existing,
                "message": f"«{upvoted_existing['title']}» уже в очереди — голос засчитан!",
            }

        asyncio.create_task(self.play_next_if_idle())
        self._schedule_prefetch()
        assert created_item is not None
        return {
            "ok": True,
            "upvoted": False,
            "item": created_item,
            "message": f"Добавлено: {created_item['title']}",
        }

    async def toggle_vote(self, item_id: int, device_id: str) -> dict[str, Any]:
        settings = await get_party_settings()
        if not settings.voting_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Голосование отключено администратором",
            )
        clean_device = (device_id or "anonymous").strip()[:64] or "anonymous"

        async with self._queue_lock:
            async with get_db() as db:
                await db.execute("BEGIN IMMEDIATE")
                async with db.execute(
                    "SELECT id, status FROM queue_items WHERE id = ?", (item_id,)
                ) as cur:
                    item = await cur.fetchone()
                if not item or item["status"] == "playing":
                    await db.rollback()
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Трек не найден в очереди")

                async with db.execute(
                    "SELECT 1 FROM votes WHERE queue_item_id = ? AND device_id = ?",
                    (item_id, clean_device),
                ) as vcur:
                    exists = await vcur.fetchone()

                if exists:
                    await db.execute(
                        "DELETE FROM votes WHERE queue_item_id = ? AND device_id = ?",
                        (item_id, clean_device),
                    )
                    await db.execute(
                        "UPDATE queue_items SET votes_count = MAX(0, votes_count - 1) WHERE id = ?",
                        (item_id,),
                    )
                    voted = False
                else:
                    await db.execute(
                        "INSERT INTO votes (queue_item_id, device_id) VALUES (?, ?)",
                        (item_id, clean_device),
                    )
                    await db.execute(
                        "UPDATE queue_items SET votes_count = votes_count + 1 WHERE id = ?",
                        (item_id,),
                    )
                    voted = True

                await db.commit()
                async with db.execute("SELECT votes_count FROM queue_items WHERE id = ?", (item_id,)) as c2:
                    row = await c2.fetchone()
                    votes_count = int(row["votes_count"]) if row else 0

        await self.broadcast_state()
        return {"ok": True, "voted": voted, "votes_count": votes_count}

    async def move_item(self, item_id: int, direction: str) -> None:
        settings = await get_party_settings()
        async with self._queue_lock:
            async with get_db() as db:
                async with db.execute(
                    "SELECT * FROM queue_items WHERE status IN ('queued', 'downloading', 'ready') ORDER BY position ASC, id ASC"
                ) as cur:
                    rows = await cur.fetchall()
                items = _sort_queue_dicts([_row_to_dict(r) for r in rows], settings)
                idx = next((i for i, x in enumerate(items) if x["id"] == item_id), None)
                if idx is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Трек не найден")
                swap_idx = idx - 1 if direction == "up" else idx + 1
                if swap_idx < 0 or swap_idx >= len(items):
                    return
                a, b = items[idx], items[swap_idx]
                await db.execute("BEGIN IMMEDIATE")
                await db.execute(
                    "UPDATE queue_items SET position = ? WHERE id = ?", (b["position"], a["id"])
                )
                await db.execute(
                    "UPDATE queue_items SET position = ? WHERE id = ?", (a["position"], b["id"])
                )
                await db.commit()
        await self.broadcast_state()

    async def play_next_if_idle(self) -> None:
        async with self._play_lock:
            async with get_db() as db:
                async with db.execute(
                    "SELECT id FROM queue_items WHERE status = 'playing' LIMIT 1"
                ) as cur:
                    if await cur.fetchone():
                        return
            await self._play_next_unlocked()

    async def _handle_track_finished(self) -> None:
        async with self._play_lock:
            async with self._queue_lock:
                async with get_db() as db:
                    await db.execute("BEGIN IMMEDIATE")
                    await db.execute("DELETE FROM queue_items WHERE status = 'playing'")
                    await db.commit()
            await self._play_next_unlocked()

    async def _pick_autodj_track(self, settings: PartySettings) -> dict[str, Any] | None:
        seed_tracks = await self.get_recent_tracks_for_recommendations(10)
        exclude_ids = {t["track_id"] for t in seed_tracks if t.get("track_id")}
        rec = await get_recommendations(seed_tracks, exclude_ids, settings, limit=1)
        items = rec.get("items") or []
        return items[0] if items else None

    async def _play_next_unlocked(self) -> None:
        settings = await get_party_settings()
        is_autodj = False

        async with self._queue_lock:
            async with get_db() as db:
                async with db.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE status IN ('queued', 'downloading', 'ready')
                    ORDER BY position ASC, id ASC
                    """
                ) as cur:
                    rows = await cur.fetchall()
                ordered = _sort_queue_dicts([_row_to_dict(r) for r in rows], settings)
                item = ordered[0] if ordered else None

                if item is not None:
                    await db.execute("BEGIN IMMEDIATE")
                    await db.execute(
                        "UPDATE queue_items SET status = 'downloading' WHERE id = ?", (item["id"],)
                    )
                    await db.commit()

        if item is None and settings.auto_dj:
            auto_track = await self._pick_autodj_track(settings)
            if auto_track:
                is_autodj = True
                async with self._queue_lock:
                    async with get_db() as db:
                        await db.execute("BEGIN IMMEDIATE")
                        async with db.execute(
                            "SELECT COALESCE(MAX(position), 0) AS max_pos FROM queue_items"
                        ) as cmax:
                            max_row = await cmax.fetchone()
                            next_pos = int(max_row["max_pos"]) + 1
                        cur = await db.execute(
                            """
                            INSERT INTO queue_items (
                                source, track_id, url, title, artist, duration_sec, thumbnail_url,
                                requested_by_device_id, requested_by_name, status, position, votes_count, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'auto_dj', 'Auto-DJ', 'downloading', ?, 0, ?)
                            """,
                            (
                                auto_track["source"],
                                auto_track["track_id"],
                                auto_track["url"],
                                auto_track["title"],
                                auto_track["artist"],
                                auto_track["duration_sec"],
                                auto_track["thumbnail_url"],
                                next_pos,
                                _now_iso(),
                            ),
                        )
                        new_id = cur.lastrowid
                        await db.commit()
                        async with db.execute("SELECT * FROM queue_items WHERE id = ?", (new_id,)) as c2:
                            item = _row_to_dict(await c2.fetchone())

        if item is None:
            await self.broadcast_state()
            return

        await self.broadcast_state()

        try:
            audio_path = await self.cache.ensure_downloaded(item["source"], item["track_id"], item["url"])
        except Exception as exc:
            logger.error("Failed to download track %s (%s): %s", item["id"], item["url"], exc)
            async with self._queue_lock:
                async with get_db() as db:
                    await db.execute("BEGIN IMMEDIATE")
                    await db.execute("DELETE FROM queue_items WHERE id = ?", (item["id"],))
                    await db.commit()
            await self.broadcast_state()
            if not is_autodj:
                await self._play_next_unlocked()
            return

        async with self._queue_lock:
            async with get_db() as db:
                async with db.execute("SELECT id FROM queue_items WHERE id = ?", (item["id"],)) as cur:
                    still_exists = await cur.fetchone()
                if not still_exists:
                    await self.broadcast_state()
                    return
                await db.execute("BEGIN IMMEDIATE")
                await db.execute("DELETE FROM queue_items WHERE status = 'playing'")
                await db.execute(
                    "UPDATE queue_items SET status = 'playing', file_path = ? WHERE id = ?",
                    (str(audio_path), item["id"]),
                )
                await db.execute(
                    """
                    INSERT INTO play_history (
                        source, track_id, url, title, artist, duration_sec, thumbnail_url,
                        requested_by_device_id, requested_by_name, played_at, auto_dj
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["source"],
                        item["track_id"],
                        item["url"],
                        item["title"],
                        item["artist"],
                        item["duration_sec"],
                        item["thumbnail_url"],
                        item["requested_by_device_id"],
                        item["requested_by_name"],
                        _now_iso(),
                        1 if item["requested_by_device_id"] == "auto_dj" else 0,
                    ),
                )
                await db.commit()

        await self.player.load_file(str(audio_path), suppress_previous_end=False)
        await self.broadcast_state()
        self._schedule_prefetch()

    def _schedule_prefetch(self) -> None:
        task = asyncio.create_task(self._prefetch_upcoming())
        self._prefetch_tasks.add(task)
        task.add_done_callback(self._prefetch_tasks.discard)

    async def _prefetch_upcoming(self) -> None:
        try:
            settings = await get_party_settings()
            async with get_db() as db:
                async with db.execute(
                    "SELECT * FROM queue_items WHERE status IN ('queued', 'ready') ORDER BY position ASC, id ASC"
                ) as cur:
                    rows = await cur.fetchall()
            ordered = _sort_queue_dicts([_row_to_dict(r) for r in rows], settings)[:PREFETCH_COUNT]
            for item in ordered:
                if item["status"] != "queued":
                    continue
                try:
                    path = await self.cache.ensure_downloaded(item["source"], item["track_id"], item["url"])
                    async with self._queue_lock:
                        async with get_db() as db:
                            await db.execute("BEGIN IMMEDIATE")
                            await db.execute(
                                "UPDATE queue_items SET status = 'ready', file_path = ? WHERE id = ? AND status = 'queued'",
                                (str(path), item["id"]),
                            )
                            await db.commit()
                    await self.broadcast_state()
                except Exception as exc:
                    logger.warning("Prefetch failed for %s: %s", item["url"], exc)
        except asyncio.CancelledError:
            pass

    async def skip(self) -> None:
        async with self._play_lock:
            async with self._queue_lock:
                async with get_db() as db:
                    await db.execute("BEGIN IMMEDIATE")
                    await db.execute("DELETE FROM queue_items WHERE status = 'playing'")
                    await db.commit()
            try:
                await self.player.stop_playback(suppress_end=True)
            except Exception:
                pass
            await self._play_next_unlocked()

    async def toggle_pause(self) -> bool:
        paused = await self.player.toggle_pause()
        await self.broadcast_state()
        return paused

    async def set_volume(self, volume: int) -> int:
        vol = await self.player.set_volume(volume)
        status_data = await self.player.get_status()
        await self.ws.broadcast("progress", status_data)
        return vol

    async def remove_item(self, item_id: int) -> None:
        was_playing = False
        async with self._queue_lock:
            async with get_db() as db:
                async with db.execute("SELECT status FROM queue_items WHERE id = ?", (item_id,)) as cur:
                    row = await cur.fetchone()
                if not row:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Трек не найден")
                was_playing = row["status"] == "playing"
                await db.execute("BEGIN IMMEDIATE")
                await db.execute("DELETE FROM queue_items WHERE id = ?", (item_id,))
                await db.commit()
        if was_playing:
            await self.skip()
        else:
            await self.broadcast_state()

    async def clear_queue(self) -> None:
        async with self._queue_lock:
            async with get_db() as db:
                await db.execute("BEGIN IMMEDIATE")
                await db.execute("DELETE FROM queue_items WHERE status != 'playing'")
                await db.commit()
        await self.broadcast_state()

    async def get_history(self, limit: int = 100) -> list[dict[str, Any]]:
        async with get_db() as db:
            async with db.execute(
                "SELECT * FROM play_history ORDER BY id DESC LIMIT ?", (limit,)
            ) as cur:
                rows = await cur.fetchall()
        return [
            {
                "id": r["id"],
                "source": r["source"],
                "track_id": r["track_id"],
                "url": r["url"],
                "title": r["title"],
                "artist": r["artist"],
                "duration_sec": r["duration_sec"],
                "thumbnail_url": r["thumbnail_url"],
                "requested_by_name": r["requested_by_name"],
                "played_at": r["played_at"],
                "auto_dj": bool(r["auto_dj"]),
            }
            for r in rows
        ]

    async def get_recent_tracks_for_recommendations(self, limit: int = 10) -> list[dict[str, Any]]:
        tracks: list[dict[str, Any]] = []
        seen: set[str] = set()
        async with get_db() as db:
            async with db.execute(
                "SELECT source, track_id, title, artist FROM queue_items ORDER BY id DESC LIMIT ?",
                (limit,),
            ) as cur:
                for r in await cur.fetchall():
                    if r["track_id"] not in seen:
                        seen.add(r["track_id"])
                        tracks.append(dict(r))
            if len(tracks) < limit:
                async with db.execute(
                    "SELECT source, track_id, title, artist FROM play_history ORDER BY id DESC LIMIT ?",
                    (limit,),
                ) as cur:
                    for r in await cur.fetchall():
                        if r["track_id"] not in seen:
                            seen.add(r["track_id"])
                            tracks.append(dict(r))
                            if len(tracks) >= limit:
                                break
        return tracks[:limit]

    async def get_active_track_ids(self) -> set[str]:
        async with get_db() as db:
            async with db.execute("SELECT track_id FROM queue_items") as cur:
                return {str(r["track_id"]) for r in await cur.fetchall()}

    def reset_quiet_hours_trigger(self) -> None:
        self._quiet_window_applied = False

    async def check_quiet_hours(self) -> None:
        settings = await get_party_settings()
        active = is_quiet_hours_now(settings)
        if active and not self._quiet_window_applied:
            self._quiet_window_applied = True
            status_data = await self.player.get_status()
            if status_data["volume"] > settings.quiet_hours_volume:
                logger.info(
                    "Quiet hours active (%s-%s): lowering volume from %s%% to %s%%",
                    settings.quiet_hours_start,
                    settings.quiet_hours_end,
                    status_data["volume"],
                    settings.quiet_hours_volume,
                )
                await self.player.set_volume(settings.quiet_hours_volume)
            await self.broadcast_state()
        elif not active and self._quiet_window_applied:
            self._quiet_window_applied = False
            await self.broadcast_state()

    async def _progress_loop(self) -> None:
        ticks = 0
        try:
            while True:
                await asyncio.sleep(1.0)
                ticks += 1
                if ticks % 5 == 0:
                    try:
                        await self.check_quiet_hours()
                    except Exception as exc:
                        logger.warning("Quiet hours check failed: %s", exc)
                if self.ws.client_count == 0:
                    continue
                status_data = await self.player.get_status()
                if status_data["is_playing"]:
                    await self.ws.broadcast("progress", status_data)
        except asyncio.CancelledError:
            pass
