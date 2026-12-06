import asyncio
import logging
import re
from typing import Any


logger = logging.getLogger("jukebox.bluetooth")
MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
MAC_LIKE_NAME_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


class BluetoothManager:
    """Manages BlueZ Bluetooth devices via bluetoothctl."""

    def __init__(self) -> None:
        self._scan_task: asyncio.Task[None] | None = None

    @property
    def is_scanning(self) -> bool:
        return self._scan_task is not None and not self._scan_task.done()

    def _validate_mac(self, mac: str) -> str:
        clean = mac.strip().upper()
        if not MAC_RE.match(clean):
            raise ValueError("Некорректный MAC-адрес устройства")
        return clean

    async def _run_bt(self, *args: str, timeout: float = 12.0) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "bluetoothctl",
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError(f"bluetoothctl {' '.join(args)} timed out")
        return proc.returncode or 0, out.decode(errors="ignore"), err.decode(errors="ignore")

    async def _get_device_info(self, mac: str, fallback_name: str) -> dict[str, Any]:
        rc, out, _ = await self._run_bt("info", mac, timeout=5.0)
        if rc != 0 and not out:
            return {
                "mac": mac,
                "name": fallback_name,
                "paired": False,
                "trusted": False,
                "connected": False,
                "icon": "",
            }

        def _extract(prefix: str) -> str:
            for line in out.splitlines():
                stripped = line.strip()
                if stripped.startswith(prefix):
                    return stripped[len(prefix) :].strip()
            return ""

        name = _extract("Name:") or _extract("Alias:") or fallback_name
        return {
            "mac": mac,
            "name": name,
            "paired": _extract("Paired:").lower() == "yes",
            "trusted": _extract("Trusted:").lower() == "yes",
            "connected": _extract("Connected:").lower() == "yes",
            "icon": _extract("Icon:"),
        }

    async def list_devices(self) -> list[dict[str, Any]]:
        rc, out, err = await self._run_bt("devices", timeout=6.0)
        if rc != 0 and not out:
            logger.warning("bluetoothctl devices failed: %s", err)
            return []

        raw_devices: list[tuple[str, str]] = []
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("Device "):
                continue
            parts = line.split(" ", 2)
            if len(parts) < 3:
                continue
            mac, name = parts[1].strip().upper(), parts[2].strip()
            if not MAC_RE.match(mac):
                continue
            # Filter unnamed / MAC-only BLE spam devices
            if not name or MAC_LIKE_NAME_RE.match(name):
                continue
            raw_devices.append((mac, name))

        sem = asyncio.Semaphore(5)

        async def _bounded_info(mac: str, name: str) -> dict[str, Any]:
            async with sem:
                return await self._get_device_info(mac, name)

        devices = await asyncio.gather(*(_bounded_info(m, n) for m, n in raw_devices))
        devices.sort(key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))
        return list(devices)

    async def start_scan(self, duration_sec: int = 12) -> bool:
        if self.is_scanning:
            return False
        duration = max(5, min(20, int(duration_sec)))

        async def _scan() -> None:
            try:
                await self._run_bt("--timeout", str(duration), "scan", "on", timeout=float(duration + 5))
            except Exception as exc:
                logger.warning("Bluetooth scan ended with error: %s", exc)

        self._scan_task = asyncio.create_task(_scan())
        return True

    async def connect_device(self, mac: str) -> dict[str, Any]:
        clean_mac = self._validate_mac(mac)
        info = await self._get_device_info(clean_mac, clean_mac)
        if not info["paired"]:
            rc, out, err = await self._run_bt("pair", clean_mac, timeout=20.0)
            if rc != 0 and "AlreadyExists" not in out + err:
                raise RuntimeError(f"Ошибка сопряжения: {(err or out).strip()}")
        await self._run_bt("trust", clean_mac, timeout=6.0)
        rc, out, err = await self._run_bt("connect", clean_mac, timeout=15.0)
        if rc != 0:
            raise RuntimeError(f"Не удалось подключиться: {(err or out).strip()}")
        return await self._get_device_info(clean_mac, info["name"])

    async def disconnect_device(self, mac: str) -> dict[str, Any]:
        clean_mac = self._validate_mac(mac)
        rc, out, err = await self._run_bt("disconnect", clean_mac, timeout=10.0)
        if rc != 0:
            raise RuntimeError(f"Не удалось отключиться: {(err or out).strip()}")
        return await self._get_device_info(clean_mac, clean_mac)
