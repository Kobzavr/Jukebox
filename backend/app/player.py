import asyncio
import json
import logging
from pathlib import Path
from typing import Awaitable, Callable, Any

from .config import DEFAULT_VOLUME, MPV_SOCKET


logger = logging.getLogger("jukebox.player")


class MpvPlayer:
    """Headless mpv controller using JSON IPC over a Unix domain socket."""

    def __init__(self, socket_path: Path = MPV_SOCKET) -> None:
        self.socket_path = socket_path
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._req_id = 0
        self._cmd_lock = asyncio.Lock()
        self._on_track_finished: Callable[[], Awaitable[None]] | None = None
        self._suppress_next_end = False
        self._volume = DEFAULT_VOLUME

    def set_on_track_finished(self, callback: Callable[[], Awaitable[None]]) -> None:
        self._on_track_finished = callback

    @property
    def connected(self) -> bool:
        return (
            self._proc is not None
            and self._proc.returncode is None
            and self._writer is not None
            and not self._writer.is_closing()
        )

    async def start(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink(missing_ok=True)

        self._proc = await asyncio.create_subprocess_exec(
            "mpv",
            "--no-video",
            "--idle=yes",
            "--no-terminal",
            "--audio-display=no",
            f"--volume={self._volume}",
            f"--input-ipc-server={self.socket_path}",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        # Wait for mpv to create the IPC socket
        for _ in range(50):
            if self.socket_path.exists():
                break
            if self._proc.returncode is not None:
                err = await self._proc.stderr.read() if self._proc.stderr else b""
                raise RuntimeError(f"mpv exited early: {err.decode(errors='ignore')}")
            await asyncio.sleep(0.1)

        if not self.socket_path.exists():
            raise RuntimeError(f"mpv IPC socket was not created at {self.socket_path}")

        self._reader, self._writer = await asyncio.open_unix_connection(str(self.socket_path))
        self._read_task = asyncio.create_task(self._read_loop())
        logger.info("mpv started and IPC connected at %s", self.socket_path)

    async def stop(self) -> None:
        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
            self._read_task = None

        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None

        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        self._proc = None
        self.socket_path.unlink(missing_ok=True)

    async def _read_loop(self) -> None:
        assert self._reader is not None
        try:
            while True:
                raw = await self._reader.readline()
                if not raw:
                    break
                try:
                    msg = json.loads(raw.decode("utf-8", errors="ignore"))
                except json.JSONDecodeError:
                    continue

                req_id = msg.get("request_id")
                if isinstance(req_id, int) and req_id in self._pending:
                    fut = self._pending.pop(req_id)
                    if not fut.done():
                        fut.set_result(msg)
                    continue

                event = msg.get("event")
                if event == "end-file":
                    reason = msg.get("reason")
                    if self._suppress_next_end:
                        self._suppress_next_end = False
                        continue
                    if reason in ("eof", "error") and self._on_track_finished:
                        asyncio.create_task(self._on_track_finished())
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("mpv read loop ended: %s", exc)
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("mpv IPC disconnected"))
            self._pending.clear()

    async def _command(self, *args: Any) -> Any:
        if not self.connected or self._writer is None:
            raise RuntimeError("mpv не подключён")
        async with self._cmd_lock:
            self._req_id += 1
            req_id = self._req_id
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[dict[str, Any]] = loop.create_future()
            self._pending[req_id] = fut
            payload = json.dumps({"command": list(args), "request_id": req_id}) + "\n"
            self._writer.write(payload.encode("utf-8"))
            await self._writer.drain()
        try:
            res = await asyncio.wait_for(fut, timeout=3.0)
        except Exception:
            self._pending.pop(req_id, None)
            raise
        if res.get("error") not in (None, "success"):
            raise RuntimeError(f"mpv error: {res.get('error')}")
        return res.get("data")

    async def _get_prop(self, name: str, default: Any = None) -> Any:
        try:
            return await self._command("get_property", name)
        except Exception:
            return default

    async def load_file(self, path: str, suppress_previous_end: bool = False) -> None:
        if suppress_previous_end:
            self._suppress_next_end = True
        await self._command("loadfile", path, "replace")
        await self._command("set_property", "pause", False)

    async def stop_playback(self, suppress_end: bool = True) -> None:
        if suppress_end:
            self._suppress_next_end = True
        await self._command("stop")

    async def set_pause(self, paused: bool) -> bool:
        await self._command("set_property", "pause", bool(paused))
        return bool(paused)

    async def toggle_pause(self) -> bool:
        current = bool(await self._get_prop("pause", False))
        new_val = not current
        await self._command("set_property", "pause", new_val)
        return new_val

    async def set_volume(self, volume: int) -> int:
        clamped = max(0, min(100, int(volume)))
        self._volume = clamped
        if self.connected:
            await self._command("set_property", "volume", clamped)
        return clamped

    async def get_status(self) -> dict[str, Any]:
        if not self.connected:
            return {
                "connected": False,
                "is_playing": False,
                "paused": False,
                "position_sec": 0.0,
                "duration_sec": 0.0,
                "volume": self._volume,
            }
        idle = bool(await self._get_prop("idle-active", True))
        paused = bool(await self._get_prop("pause", False))
        pos = float(await self._get_prop("time-pos", 0.0) or 0.0)
        dur = float(await self._get_prop("duration", 0.0) or 0.0)
        vol = int(round(float(await self._get_prop("volume", self._volume) or self._volume)))
        self._volume = vol
        return {
            "connected": True,
            "is_playing": not idle,
            "paused": paused,
            "position_sec": max(0.0, round(pos, 1)),
            "duration_sec": max(0.0, round(dur, 1)),
            "volume": vol,
        }
