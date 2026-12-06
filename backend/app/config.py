from pathlib import Path
import os


BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

DATA_DIR = Path(os.environ.get("JUKEBOX_DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
DB_PATH = DATA_DIR / "jukebox.db"
CACHE_DIR = DATA_DIR / "cache"
COOKIES_PATH = DATA_DIR / "cookies.txt"
MPV_SOCKET = Path(os.environ.get("JUKEBOX_MPV_SOCKET", "/tmp/jukebox-mpv.sock"))
FRONTEND_DIST_DIR = Path(
    os.environ.get("JUKEBOX_FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist"))
).resolve()

CACHE_MAX_BYTES = int(os.environ.get("JUKEBOX_CACHE_MAX_MB", "500")) * 1024 * 1024
PREFETCH_COUNT = int(os.environ.get("JUKEBOX_PREFETCH_COUNT", "2"))
DEFAULT_VOLUME = 80
SESSION_COOKIE_NAME = "jukebox_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600
