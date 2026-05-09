from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from app.config import Settings
from app import db
from app import nws

logger = logging.getLogger(__name__)


class ForecastSyncService:
    def __init__(self, settings: Settings, http: httpx.AsyncClient, connection) -> None:
        self._settings = settings
        self._http = http
        self._conn = connection

    async def sync_once(self) -> int:
        if not self._settings.lat or not self._settings.lon:
            logger.error("Location not configured; set config.json or FORECAST_LOCATION_LAT/LON")
            return 0

        retrieved_at = db.utc_now()
        rows = await nws.fetch_hourly_temperature_window(
            lat=self._settings.lat,
            lon=self._settings.lon,
            user_agent=self._settings.user_agent,
            retrieved_at=retrieved_at,
            horizon_hours=72,
            client=self._http,
        )
        if not rows:
            return 0

        db.insert_observations(
            self._conn,
            lat=self._settings.lat,
            lon=self._settings.lon,
            retrieved_at=retrieved_at,
            rows=rows,
        )
        logger.info(
            "Stored %s hourly forecasts for %s,%s at %s",
            len(rows),
            self._settings.lat,
            self._settings.lon,
            retrieved_at.isoformat(),
        )
        return len(rows)
