from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

NWS_BASE = "https://api.weather.gov"


class NWSClientError(Exception):
    pass


def _parse_period_start(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _temperature_from_period(period: dict[str, Any]) -> tuple[float, str]:
    raw = period.get("temperature")
    unit = period.get("temperatureUnit") or "F"
    if isinstance(raw, dict):
        val = raw.get("value")
        if val is None:
            raise NWSClientError("Hourly period missing temperature value")
        return float(val), str(unit)
    if raw is None:
        raise NWSClientError("Hourly period missing temperature")
    return float(raw), str(unit)


async def fetch_hourly_temperature_window(
    *,
    lat: str,
    lon: str,
    user_agent: str,
    retrieved_at: datetime,
    horizon_hours: int = 72,
    client: httpx.AsyncClient | None = None,
) -> list[tuple[datetime, float, str]]:
    """
    Query /points then hourly forecast; return rows for the next ``horizon_hours``
    after retrieval time using each period's ``startTime`` (converted to UTC).
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=60.0)

    headers = {
        "User-Agent": user_agent,
        "Accept": "application/geo+json",
    }

    try:
        points_url = f"{NWS_BASE}/points/{lat},{lon}"
        r = await client.get(points_url, headers=headers)
        if r.status_code == 404:
            raise NWSClientError(f"No forecast grid for coordinates {lat},{lon}")
        r.raise_for_status()
        props = r.json().get("properties") or {}
        hourly_url = props.get("forecastHourly")
        if not hourly_url:
            raise NWSClientError("Missing forecastHourly URL in /points response")

        h = await client.get(hourly_url, headers=headers)
        h.raise_for_status()
        data = h.json()
        periods = (data.get("properties") or {}).get("periods") or []

        end_exclusive = retrieved_at.astimezone(timezone.utc) + timedelta(
            hours=horizon_hours
        )
        retrieval_utc = retrieved_at.astimezone(timezone.utc)

        rows: list[tuple[datetime, float, str]] = []
        for p in periods:
            st = p.get("startTime")
            et = p.get("endTime")
            if not st or not et:
                continue
            start_utc = _parse_period_start(st).astimezone(timezone.utc)
            end_utc = _parse_period_start(et).astimezone(timezone.utc)
            # Include hours that overlap (retrieval, retrieval + horizon]
            if end_utc <= retrieval_utc or start_utc >= end_exclusive:
                continue
            temp, unit = _temperature_from_period(p)
            rows.append((start_utc, temp, unit))

        rows.sort(key=lambda x: x[0])
        if len(rows) > horizon_hours:
            rows = rows[:horizon_hours]
        if not rows:
            logger.warning(
                "No hourly periods in %s-hour window starting at %s",
                horizon_hours,
                retrieval_utc.isoformat(),
            )
        return rows
    finally:
        if own_client and client is not None:
            await client.aclose()
