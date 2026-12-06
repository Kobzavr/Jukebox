from datetime import datetime, time as dtime
import json
import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .db import get_setting, set_setting


PARTY_SETTINGS_KEY = "party_settings"
TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class PartySettings(BaseModel):
    language: str = "ru"
    fair_queue: bool = False
    voting_enabled: bool = True
    auto_dj: bool = False
    guest_volume_control: bool = False
    quiet_hours_enabled: bool = False
    quiet_hours_start: str = "21:00"
    quiet_hours_end: str = "08:00"
    quiet_hours_volume: int = Field(default=20, ge=0, le=100)
    max_tracks_per_guest: int = Field(default=0, ge=0, le=50)
    max_duration_sec: int = Field(default=600, ge=0, le=7200)
    repeat_cooldown_min: int = Field(default=60, ge=0, le=1440)
    ai_enabled: bool = False
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    wifi_ssid: str = ""
    wifi_password: str = ""
    wifi_security: str = "WPA"

    @field_validator("language")
    @classmethod
    def _validate_language(cls, v: str) -> str:
        val = (v or "ru").strip().lower()
        return val if val in ("ru", "en") else "ru"

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _validate_time(cls, v: str) -> str:
        val = (v or "").strip()
        if not TIME_HHMM_RE.match(val):
            return "21:00"
        return val

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "fair_queue": self.fair_queue,
            "voting_enabled": self.voting_enabled,
            "auto_dj": self.auto_dj,
            "guest_volume_control": self.guest_volume_control,
            "quiet_hours_enabled": self.quiet_hours_enabled,
            "quiet_hours_start": self.quiet_hours_start,
            "quiet_hours_end": self.quiet_hours_end,
            "quiet_hours_volume": self.quiet_hours_volume,
            "max_tracks_per_guest": self.max_tracks_per_guest,
            "max_duration_sec": self.max_duration_sec,
            "repeat_cooldown_min": self.repeat_cooldown_min,
            "ai_enabled": self.ai_enabled,
        }

    def to_admin_dict(self) -> dict[str, Any]:
        data = self.model_dump()
        has_key = bool(data.pop("ai_api_key", ""))
        data["ai_api_key_set"] = has_key
        return data


def _parse_hhmm(value: str, fallback: dtime) -> dtime:
    m = TIME_HHMM_RE.match((value or "").strip())
    if not m:
        return fallback
    return dtime(hour=int(m.group(1)), minute=int(m.group(2)))


def is_quiet_hours_now(settings: PartySettings, now: datetime | None = None) -> bool:
    if not settings.quiet_hours_enabled:
        return False
    current = (now or datetime.now()).time()
    start = _parse_hhmm(settings.quiet_hours_start, dtime(21, 0))
    end = _parse_hhmm(settings.quiet_hours_end, dtime(8, 0))
    if start == end:
        return False
    if start < end:
        return start <= current < end
    # Wraps past midnight (e.g. 21:00 -> 08:00)
    return current >= start or current < end


async def get_party_settings() -> PartySettings:
    raw = await get_setting(PARTY_SETTINGS_KEY)
    if not raw:
        return PartySettings()
    try:
        return PartySettings.model_validate_json(raw)
    except Exception:
        return PartySettings()


async def update_party_settings(patch: dict[str, Any]) -> PartySettings:
    current = await get_party_settings()
    merged = current.model_dump()

    clear_key = bool(patch.pop("clear_ai_api_key", False))
    for key, val in patch.items():
        if key not in merged:
            continue
        if key == "ai_api_key":
            if clear_key:
                merged["ai_api_key"] = ""
            elif isinstance(val, str) and val.strip():
                merged["ai_api_key"] = val.strip()
        elif isinstance(val, str):
            merged[key] = val.strip()
        else:
            merged[key] = val

    if clear_key:
        merged["ai_api_key"] = ""

    updated = PartySettings.model_validate(merged)
    await set_setting(PARTY_SETTINGS_KEY, json.dumps(updated.model_dump(), ensure_ascii=False))
    return updated
