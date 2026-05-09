from __future__ import annotations

import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from app import db
from app.config import Settings, load_settings, normalize_coord
from app.service import ForecastSyncService

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_settings: Settings | None = None
_http: httpx.AsyncClient | None = None
_db_conn = None
_scheduler: AsyncIOScheduler | None = None
_sync_service: ForecastSyncService | None = None
_poll_lock = asyncio.Lock()


class ForecastVariationQuery(BaseModel):
    lat: str
    lon: str
    date: str = Field(description="Calendar date in UTC, YYYY-MM-DD")
    utc_hour: int = Field(ge=0, le=23)


class ForecastVariationResponse(BaseModel):
    lat: str
    lon: str
    forecast_hour_utc: str
    lowest_forecast_temperature: float | None
    highest_forecast_temperature: float | None
    temperature_unit: str | None
    observation_count: int


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _settings, _http, _db_conn, _scheduler, _sync_service

    conn_mgr = None
    _settings = load_settings()
    if not _settings.lat or not _settings.lon:
        logger.warning(
            "Starting without location: populate %s or set FORECAST_LOCATION_LAT/LON",
            os.environ.get("CONFIG_PATH", "/app/config.json"),
        )

    _http = httpx.AsyncClient(timeout=60.0)
    conn_mgr = db.connect(_settings.database_path)
    _db_conn = conn_mgr.__enter__()

    _sync_service = ForecastSyncService(_settings, _http, _db_conn)

    _scheduler = AsyncIOScheduler(timezone="UTC")

    async def run_poll():
        async with _poll_lock:
            await _sync_service.sync_once()

    await run_poll()

    _scheduler.add_job(
        run_poll,
        IntervalTrigger(minutes=_settings.poll_interval_minutes),
        id="forecast_poll",
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()

    logger.info(
        "Scheduler: every %s minutes; DB=%s; location=%s,%s",
        _settings.poll_interval_minutes,
        _settings.database_path,
        _settings.lat,
        _settings.lon,
    )

    yield

    if _scheduler:
        _scheduler.shutdown(wait=False)
    if conn_mgr is not None:
        conn_mgr.__exit__(None, None, None)
    _db_conn = None
    if _http:
        await _http.aclose()


app = FastAPI(title="NWS Forecast Variation Tracker", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "configured": bool(_settings and _settings.lat and _settings.lon)}


@app.post("/api/forecast-variation", response_model=ForecastVariationResponse)
def forecast_variation(body: ForecastVariationQuery):
    if _db_conn is None:
        raise HTTPException(status_code=503, detail="Database not initialized")

    if not DATE_RE.match(body.date):
        raise HTTPException(
            status_code=400,
            detail="date must be YYYY-MM-DD (UTC calendar date)",
        )

    lat = normalize_coord(body.lat)
    lon = normalize_coord(body.lon)

    try:
        y, mo, d = (int(body.date[0:4]), int(body.date[5:7]), int(body.date[8:10]))
        fh = datetime(y, mo, d, body.utc_hour, 0, 0, tzinfo=timezone.utc)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid date or hour: {e}") from e

    low, high, unit, cnt = db.query_min_max_for_hour(
        _db_conn, lat=lat, lon=lon, forecast_hour_start_utc=fh
    )

    if cnt == 0:
        raise HTTPException(
            status_code=404,
            detail="No stored forecasts for that location and UTC hour",
        )

    return ForecastVariationResponse(
        lat=lat,
        lon=lon,
        forecast_hour_utc=fh.replace(microsecond=0).isoformat(),
        lowest_forecast_temperature=low,
        highest_forecast_temperature=high,
        temperature_unit=unit,
        observation_count=cnt,
    )


@app.get("/api/forecast-variation")
def forecast_variation_get(
    lat: str,
    lon: str,
    date: str,
    utc_hour: Annotated[int, Query(ge=0, le=23)],
):
    return forecast_variation(
        ForecastVariationQuery(lat=lat, lon=lon, date=date, utc_hour=utc_hour),
    )


def main():
    import uvicorn

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
