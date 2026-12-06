import asyncio
import html
import re
from typing import Any
from urllib.parse import quote

import httpx
import yt_dlp
from ytmusicapi import YTMusic

from .config import COOKIES_PATH


_ytmusic_client: YTMusic | None = None


def get_ytmusic() -> YTMusic:
    global _ytmusic_client
    if _ytmusic_client is None:
        _ytmusic_client = YTMusic()
    return _ytmusic_client


def parse_duration_text(value: Any) -> int:
    if isinstance(value, (int, float)):
        return max(0, int(value))
    if not isinstance(value, str):
        return 0
    parts = [p for p in value.strip().split(":") if p.isdigit()]
    if not parts:
        return 0
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def _pick_thumb(thumbs: Any) -> str:
    if isinstance(thumbs, list) and thumbs:
        last = thumbs[-1]
        if isinstance(last, dict):
            return str(last.get("url") or "")
    return ""


def _pick_artists(item: dict[str, Any]) -> str:
    artists = item.get("artists")
    if isinstance(artists, list):
        names = [str(a.get("name")).strip() for a in artists if isinstance(a, dict) and a.get("name")]
        if names:
            return ", ".join(names)
    return "Неизвестный исполнитель"


def normalize_ytmusic_item(item: dict[str, Any], force_source: str = "youtube") -> dict[str, Any] | None:
    video_id = item.get("videoId")
    if not video_id or not isinstance(video_id, str):
        return None
    title = str(item.get("title") or "").strip()
    if not title:
        return None
    dur = item.get("duration_seconds")
    if dur is None:
        dur = parse_duration_text(item.get("duration"))
    return {
        "source": force_source,
        "track_id": video_id,
        "url": f"https://music.youtube.com/watch?v={video_id}",
        "title": title,
        "artist": _pick_artists(item),
        "duration_sec": int(dur or 0),
        "thumbnail_url": _pick_thumb(item.get("thumbnails")),
    }


def is_spotify_url(url: str) -> bool:
    lower = url.strip().lower()
    return "open.spotify.com/" in lower or lower.startswith("spotify:")


async def search_tracks(query: str, source: str = "ytmusic", limit: int = 15) -> list[dict[str, Any]]:
    clean = query.strip()
    if not clean:
        return []
    src = source.lower().strip()

    if src in ("ytmusic", "youtube"):
        yt_filter = "songs" if src == "ytmusic" else "videos"

        def _yt_search() -> list[dict[str, Any]]:
            yt = get_ytmusic()
            raw = yt.search(clean, filter=yt_filter, limit=limit)
            results: list[dict[str, Any]] = []
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                norm = normalize_ytmusic_item(entry)
                if norm:
                    results.append(norm)
            return results

        return await asyncio.to_thread(_yt_search)

    if src == "soundcloud":
        def _sc_search() -> list[dict[str, Any]]:
            opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "extract_flat": True,
                "skip_download": True,
            }
            if COOKIES_PATH.is_file():
                opts["cookiefile"] = str(COOKIES_PATH)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"scsearch{min(limit, 12)}:{clean}", download=False)
            entries = info.get("entries") if isinstance(info, dict) else []
            results: list[dict[str, Any]] = []
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                track_id = str(entry.get("id") or entry.get("url") or "")
                url = str(entry.get("webpage_url") or entry.get("url") or "")
                if not track_id or not url:
                    continue
                thumb = str(entry.get("thumbnail") or _pick_thumb(entry.get("thumbnails")) or "")
                results.append(
                    {
                        "source": "soundcloud",
                        "track_id": track_id,
                        "url": url,
                        "title": str(entry.get("title") or "Без названия").strip(),
                        "artist": str(entry.get("uploader") or entry.get("channel") or "SoundCloud").strip(),
                        "duration_sec": int(entry.get("duration") or 0),
                        "thumbnail_url": thumb,
                    }
                )
            return results

        return await asyncio.to_thread(_sc_search)

    raise ValueError(f"Неподдерживаемый источник поиска: {source}")


async def resolve_spotify_url(url: str) -> dict[str, Any]:
    clean_url = url.strip()
    if clean_url.startswith("spotify:track:"):
        track_id = clean_url.split(":")[-1]
        clean_url = f"https://open.spotify.com/track/{track_id}"

    title = ""
    artist = ""

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        try:
            oembed_url = f"https://open.spotify.com/oembed?url={quote(clean_url, safe='')}"
            resp = await client.get(oembed_url)
            if resp.status_code == 200:
                data = resp.json()
                title = str(data.get("title") or "").strip()
        except Exception:
            pass

        # Enrich with artist from OpenGraph meta tags
        try:
            page = await client.get(
                clean_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; JukeboxBot/1.0)"},
            )
            if page.status_code == 200:
                body = page.text
                m_title = re.search(r'<meta\s+property="og:title"\s+content="([^"]+)"', body)
                m_desc = re.search(r'<meta\s+property="og:description"\s+content="([^"]+)"', body)
                if m_title and not title:
                    title = html.unescape(m_title.group(1)).strip()
                if m_desc:
                    desc = html.unescape(m_desc.group(1)).strip()
                    # Usually "Artist · Song · Year"
                    first_part = desc.split("·")[0].strip()
                    if first_part and "Listen to" not in first_part:
                        artist = first_part
        except Exception:
            pass

    query = f"{artist} {title}".strip() if artist else title
    if not query:
        raise ValueError("Не удалось прочитать название трека из ссылки Spotify")

    matches = await search_tracks(query, source="ytmusic", limit=3)
    if not matches:
        matches = await search_tracks(query, source="youtube", limit=3)
    if not matches:
        raise ValueError(f"Не удалось найти «{query}» на YouTube Music")
    return matches[0]
