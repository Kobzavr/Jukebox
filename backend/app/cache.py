import asyncio
import os
import re
from pathlib import Path
from typing import Any

import yt_dlp

from .config import CACHE_DIR, CACHE_MAX_BYTES, COOKIES_PATH


def _sanitize_key(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)[:80]


def _pick_thumbnail(info: dict[str, Any]) -> str:
    thumb = info.get("thumbnail")
    if isinstance(thumb, str) and thumb:
        return thumb
    thumbnails = info.get("thumbnails")
    if isinstance(thumbnails, list) and thumbnails:
        last = thumbnails[-1]
        if isinstance(last, dict):
            return str(last.get("url") or "")
    return ""


def _pick_artist(info: dict[str, Any]) -> str:
    for field in ("artist", "creator", "uploader", "channel"):
        val = info.get(field)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return "Неизвестный исполнитель"


def _detect_source(info: dict[str, Any], fallback_url: str) -> str:
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()
    if "soundcloud" in extractor or "soundcloud.com" in fallback_url.lower():
        return "soundcloud"
    if "youtube" in extractor or "youtu.be" in fallback_url.lower() or "youtube.com" in fallback_url.lower():
        return "youtube"
    return extractor or "web"


def _with_cookies(opts: dict[str, Any]) -> dict[str, Any]:
    if COOKIES_PATH.is_file():
        opts["cookiefile"] = str(COOKIES_PATH)
    return opts


class AudioCache:
    """Downloads audio via yt-dlp into an LRU-bounded cache directory."""

    def __init__(self, cache_dir: Path = CACHE_DIR, max_bytes: int = CACHE_MAX_BYTES) -> None:
        self.cache_dir = cache_dir
        self.max_bytes = max_bytes
        self._download_locks: dict[str, asyncio.Lock] = {}

    def ensure_dir(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_lock(self, cache_key: str) -> asyncio.Lock:
        lock = self._download_locks.get(cache_key)
        if lock is None:
            lock = asyncio.Lock()
            self._download_locks[cache_key] = lock
        return lock

    def _find_cached_file(self, cache_key: str) -> Path | None:
        if not self.cache_dir.exists():
            return None
        for path in self.cache_dir.glob(f"{cache_key}.*"):
            if path.is_file() and not path.name.endswith(".part") and not path.name.endswith(".ytdl"):
                return path
        return None

    async def extract_metadata(self, url: str) -> dict[str, Any]:
        def _extract() -> dict[str, Any]:
            opts = _with_cookies(
                {
                    "quiet": True,
                    "no_warnings": True,
                    "noplaylist": True,
                    "skip_download": True,
                    "extract_flat": False,
                }
            )
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if info and "entries" in info and info["entries"]:
                    info = next((e for e in info["entries"] if e), None)
                if not info:
                    raise ValueError("Не удалось получить данные о треке")
                track_id = str(info.get("id") or "")
                if not track_id:
                    raise ValueError("У ссылки отсутствует идентификатор трека")
                source = _detect_source(info, url)
                return {
                    "source": source,
                    "track_id": track_id,
                    "url": str(info.get("webpage_url") or url),
                    "title": str(info.get("title") or "Без названия").strip(),
                    "artist": _pick_artist(info),
                    "duration_sec": int(info.get("duration") or 0),
                    "thumbnail_url": _pick_thumbnail(info),
                }

        return await asyncio.to_thread(_extract)

    async def ensure_downloaded(self, source: str, track_id: str, url: str) -> Path:
        self.ensure_dir()
        cache_key = f"{_sanitize_key(source)}_{_sanitize_key(track_id)}"
        lock = self._get_lock(cache_key)
        async with lock:
            existing = self._find_cached_file(cache_key)
            if existing is not None:
                os.utime(existing, None)
                return existing

            outtmpl = str(self.cache_dir / f"{cache_key}.%(ext)s")

            def _download() -> Path:
                opts = _with_cookies(
                    {
                        "quiet": True,
                        "no_warnings": True,
                        "noplaylist": True,
                        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
                        "outtmpl": outtmpl,
                        "overwrites": False,
                    }
                )
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([url])
                downloaded = self._find_cached_file(cache_key)
                if downloaded is None:
                    raise FileNotFoundError(f"Файл кэша не найден после загрузки: {cache_key}")
                return downloaded

            path = await asyncio.to_thread(_download)
            await asyncio.to_thread(self.enforce_lru, path)
            return path

    def enforce_lru(self, protected_path: Path | None = None) -> None:
        if not self.cache_dir.exists():
            return
        files: list[tuple[float, int, Path]] = []
        total_size = 0
        for p in self.cache_dir.iterdir():
            if not p.is_file() or p.name.endswith(".part") or p.name.endswith(".ytdl"):
                continue
            stat = p.stat()
            total_size += stat.st_size
            files.append((stat.st_mtime, stat.st_size, p))
        if total_size <= self.max_bytes:
            return
        files.sort(key=lambda item: item[0])
        protected_resolved = protected_path.resolve() if protected_path else None
        for _, size, path in files:
            if total_size <= self.max_bytes:
                break
            if protected_resolved and path.resolve() == protected_resolved:
                continue
            try:
                path.unlink(missing_ok=True)
                total_size -= size
            except OSError:
                pass
