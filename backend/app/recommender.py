import asyncio
import json
import logging
import re
import time
from typing import Any

import httpx

from .search import get_ytmusic, normalize_ytmusic_item, search_tracks
from .settings_store import PartySettings


logger = logging.getLogger("jukebox.recommender")
CACHE_TTL_SEC = 60.0
_rec_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", cleaned)
        if m:
            return json.loads(m.group(0))
        raise


async def _recommend_via_ai(
    seed_tracks: list[dict[str, Any]],
    exclude_track_ids: set[str],
    settings: PartySettings,
    limit: int,
) -> list[dict[str, Any]]:
    history_lines = [
        f"- {t.get('artist', '')} — {t.get('title', '')}" for t in seed_tracks[:10]
    ]
    prompt = (
        "Ты музыкальный диджей на вечеринке. Посмотри на последние треки из очереди:\n"
        + "\n".join(history_lines)
        + "\n\nПодбери 8 реально существующих популярных похожих треков (от тех же авторов и/или в близком жанре/настроении), "
        "которых НЕТ в списке выше. Ответь строго в JSON формате без лишнего текста:\n"
        '{"recommendations": [{"artist": "Имя артиста", "title": "Название трека", "reason": "Коротко почему (3-5 слов)"}]}'
    )

    headers = {"Content-Type": "application/json"}
    if settings.ai_api_key:
        headers["Authorization"] = f"Bearer {settings.ai_api_key}"

    endpoint = f"{settings.ai_base_url.rstrip('/')}/chat/completions"
    body = {
        "model": settings.ai_model,
        "messages": [
            {"role": "system", "content": "Отвечай только валидным JSON."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(endpoint, headers=headers, json=body)
        resp.raise_for_status()
        payload = resp.json()

    content = payload["choices"][0]["message"]["content"]
    parsed = _extract_json_block(content)
    candidates = parsed.get("recommendations") or []
    if not isinstance(candidates, list):
        return []

    verified: list[dict[str, Any]] = []
    seen_ids = set(exclude_track_ids)

    for cand in candidates:
        if len(verified) >= limit:
            break
        if not isinstance(cand, dict):
            continue
        artist = str(cand.get("artist") or "").strip()
        title = str(cand.get("title") or "").strip()
        reason = str(cand.get("reason") or "AI-подборка").strip()
        if not title:
            continue
        query = f"{artist} {title}".strip()
        try:
            matches = await search_tracks(query, source="ytmusic", limit=1)
        except Exception:
            matches = []
        if not matches:
            continue
        track = matches[0]
        if track["track_id"] in seen_ids:
            continue
        seen_ids.add(track["track_id"])
        track["reason"] = reason
        verified.append(track)

    return verified


async def _recommend_via_ytmusic_radio(
    seed_tracks: list[dict[str, Any]],
    exclude_track_ids: set[str],
    limit: int,
) -> list[dict[str, Any]]:
    yt_seed = next(
        (t for t in seed_tracks if t.get("source") == "youtube" and t.get("track_id")),
        None,
    )

    def _fetch_radio() -> list[dict[str, Any]]:
        yt = get_ytmusic()
        if yt_seed:
            watch = yt.get_watch_playlist(videoId=yt_seed["track_id"], limit=20)
            raw_tracks = watch.get("tracks") if isinstance(watch, dict) else []
        else:
            raw_tracks = yt.search("party dance hits", filter="songs", limit=15)
        items: list[dict[str, Any]] = []
        for entry in raw_tracks or []:
            if not isinstance(entry, dict):
                continue
            # get_watch_playlist uses "length" instead of "duration"
            if "duration" not in entry and "length" in entry:
                entry = {**entry, "duration": entry.get("length")}
            if "thumbnails" not in entry and "thumbnail" in entry:
                entry = {**entry, "thumbnails": entry.get("thumbnail")}
            norm = normalize_ytmusic_item(entry)
            if norm:
                items.append(norm)
        return items

    candidates = await asyncio.to_thread(_fetch_radio)
    results: list[dict[str, Any]] = []
    seen = set(exclude_track_ids)
    for item in candidates:
        if item["track_id"] in seen:
            continue
        seen.add(item["track_id"])
        item["reason"] = (
            f"Похоже на {yt_seed['title']}" if yt_seed else "Популярное для старта"
        )
        results.append(item)
        if len(results) >= limit:
            break
    return results


async def get_recommendations(
    seed_tracks: list[dict[str, Any]],
    exclude_track_ids: set[str],
    settings: PartySettings,
    limit: int = 5,
    force_refresh: bool = False,
) -> dict[str, Any]:
    seed_sig = ",".join(str(t.get("track_id") or "") for t in seed_tracks[:10])
    cache_key = f"{seed_sig}|{settings.ai_enabled}|{settings.ai_model}"

    if not force_refresh and cache_key in _rec_cache:
        ts, cached = _rec_cache[cache_key]
        if time.time() - ts < CACHE_TTL_SEC:
            filtered = [
                item for item in cached["items"] if item["track_id"] not in exclude_track_ids
            ][:limit]
            if len(filtered) == len(cached["items"]) or len(filtered) >= limit:
                return {"mode": cached["mode"], "items": filtered}

    if settings.ai_enabled and settings.ai_base_url and settings.ai_model and seed_tracks:
        try:
            ai_items = await _recommend_via_ai(seed_tracks, exclude_track_ids, settings, limit)
            if ai_items:
                result = {"mode": "ai", "items": ai_items}
                _rec_cache[cache_key] = (time.time(), result)
                return result
        except Exception as exc:
            logger.warning("AI recommendations failed, falling back to YT Music Radio: %s", exc)

    try:
        radio_items = await _recommend_via_ytmusic_radio(seed_tracks, exclude_track_ids, limit)
        result = {"mode": "ytmusic_radio", "items": radio_items}
        _rec_cache[cache_key] = (time.time(), result)
        return result
    except Exception as exc:
        logger.error("Fallback recommendations failed: %s", exc)
        return {"mode": "unavailable", "items": []}
