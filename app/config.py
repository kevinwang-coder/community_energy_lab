import json
import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    lat: str
    lon: str
    poll_interval_minutes: int
    database_path: str
    user_agent: str
    config_path: str | None


def _read_json_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def normalize_coord(value: str) -> str:
    """Canonical string form for latitude/longitude keys (6 decimal places, trimmed)."""
    d = Decimal(str(value).strip()).quantize(Decimal("0.000001"))
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s != "-0" else "0"


def load_settings() -> Settings:
    config_path_raw = os.environ.get("CONFIG_PATH", "/app/config.json")
    config_path = Path(config_path_raw)
    file_cfg = _read_json_config(config_path)

    location = file_cfg.get("location") or {}
    lat = os.environ.get("FORECAST_LOCATION_LAT") or str(location.get("lat", ""))
    lon = os.environ.get("FORECAST_LOCATION_LON") or str(location.get("lon", ""))
    lat = normalize_coord(lat) if lat else ""
    lon = normalize_coord(lon) if lon else ""

    poll_raw = os.environ.get("POLL_INTERVAL_MINUTES")
    if poll_raw is not None:
        poll_interval_minutes = int(poll_raw)
    else:
        poll_interval_minutes = int(file_cfg.get("poll_interval_minutes", 60))

    database_path = os.environ.get("DATABASE_PATH", "/data/forecasts.sqlite3")
    user_agent = os.environ.get(
        "NWS_USER_AGENT",
        "(community-energy-forecast-tracker, localhost)",
    )

    resolved_config = str(config_path) if config_path.is_file() else None
    return Settings(
        lat=lat,
        lon=lon,
        poll_interval_minutes=max(1, poll_interval_minutes),
        database_path=database_path,
        user_agent=user_agent,
        config_path=resolved_config,
    )
