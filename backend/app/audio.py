import asyncio
import re
from typing import Any


SINK_LINE_RE = re.compile(r"^\s*[│| ]*(\*?)\s*(\d+)\.\s+(.+?)(?:\s+\[vol:\s*([0-9.]+).*\])?\s*$")


class AudioManager:
    """Manages PipeWire/WirePlumber audio sinks via wpctl."""

    async def _run_wpctl(self, *args: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            "wpctl",
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        if proc.returncode != 0:
            raise RuntimeError(err.decode(errors="ignore").strip() or "Ошибка wpctl")
        return out.decode(errors="ignore")

    async def list_sinks(self) -> list[dict[str, Any]]:
        out = await self._run_wpctl("status")
        in_audio = False
        in_sinks = False
        sinks: list[dict[str, Any]] = []

        for raw_line in out.splitlines():
            stripped = raw_line.strip()
            if stripped == "Audio":
                in_audio = True
                in_sinks = False
                continue
            if stripped in ("Video", "Settings"):
                in_audio = False
                in_sinks = False
                continue
            if not in_audio:
                continue

            if "Sinks:" in stripped:
                in_sinks = True
                continue
            if in_sinks and any(
                marker in stripped for marker in ("Sources:", "Filters:", "Streams:", "Devices:")
            ):
                in_sinks = False
                continue
            if not in_sinks:
                continue

            m = SINK_LINE_RE.match(raw_line)
            if not m:
                continue
            is_default = m.group(1) == "*"
            sink_id = int(m.group(2))
            name = m.group(3).strip()
            vol = float(m.group(4)) if m.group(4) else None
            sinks.append(
                {
                    "id": sink_id,
                    "name": name,
                    "is_default": is_default,
                    "volume": vol,
                }
            )
        return sinks

    async def set_default_sink(self, sink_id: int) -> None:
        await self._run_wpctl("set-default", str(int(sink_id)))
