# Community Energy — NWS Forecast Variation Tracker

Python service that periodically pulls hourly temperature forecasts from the [National Weather Service API](https://www.weather.gov/documentation/services-web-api) (`api.weather.gov`), stores the next **72 hours** of hourly predictions **each run** in a local SQLite database, and exposes an HTTP API to query the **lowest** and **highest** temperature ever recorded in that database for a given location, UTC calendar date, and UTC hour (0–23).

## Configuration

The service reads **`/app/config.json`** inside the container (override path with **`CONFIG_PATH`**). Shape:

```json
{
  "location": {
    "lat": "39.7456",
    "lon": "-97.0892"
  },
  "poll_interval_minutes": 60
}
```

Environment overrides:

| Variable | Description |
| --- | --- |
| `FORECAST_LOCATION_LAT` / `FORECAST_LOCATION_LON` | Override latitude/longitude (strings). |
| `POLL_INTERVAL_MINUTES` | Poll interval in minutes (minimum 1; default from file or 60). |
| `DATABASE_PATH` | SQLite file path (default `/data/forecasts.sqlite3`). |
| `CONFIG_PATH` | JSON config path (default `/app/config.json`). |
| `NWS_USER_AGENT` | **Required by NWS** — identifies your client (see their docs). Default: `(community-energy-forecast-tracker, localhost)`. |
| `HOST` / `PORT` | Bind address/port for uvicorn (`0.0.0.0` / `8000`). |

## Build and run (Docker)

```bash
docker build -t forecast-tracker .
docker run --rm -p 8000:8000 -v forecast_data:/data forecast-tracker
```

Mount a host config to change location or interval:

```bash
docker run --rm -p 8000:8000 ^
  -v %cd%/my-config.json:/app/config.json ^
  -v forecast_data:/data ^
  forecast-tracker
```

## Local development (without Docker)

```bash
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
$env:CONFIG_PATH = "$(pwd)\config.example.json"
$env:DATABASE_PATH = "$(pwd)\data\forecasts.sqlite3"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run from the repository root (`community_energy`) so `app` is importable, or set `PYTHONPATH` to that directory.

## API

### Health

`GET /health`

### Forecast variation for a UTC hour

`POST /api/forecast-variation`

```json
{
  "lat": "39.7456",
  "lon": "-97.0892",
  "date": "2026-05-10",
  "utc_hour": 15
}
```

Equivalent query string:

`GET /api/forecast-variation?lat=39.7456&lon=-97.0892&date=2026-05-10&utc_hour=15`

**Response**

- `forecast_hour_utc`: start of that hour in UTC (ISO-8601).
- `lowest_forecast_temperature` / `highest_forecast_temperature`: min/max over **all stored rows** whose forecast validity hour matches exactly (every poll adds a snapshot for each hour in the 72-hour window).
- `temperature_unit`: unit from NWS hourly product (typically `F`).
- `observation_count`: number of contributing rows.

`404` if there is no data for that normalized location/date/hour.

## Assumptions

1. **`date` + `utc_hour` are interpreted in UTC** — The query identifies the forecast validity hour as the UTC wall-clock interval `[YYYY-MM-DDTHH:00:00Z, ...)`, regardless of the location’s local time zone.

2. **Forecast hour identity** — Each stored row is keyed by **NWS hourly period `startTime`**, converted to UTC with the same normalization (no microseconds) used on query, so lookups match hourly grid boundaries.

3. **Temperature unit** — Values are stored as returned by the hourly endpoint (typically Fahrenheit with `temperatureUnit`: `F`). Min/max assumes a single comparable unit across rows for that location/hour.

4. **Location matching** — Lat/lon are normalized to six decimal fractional digits (then trailing zeros stripped) before storage and lookup so `"39.7456"` and `"39.745600"` match.

5. **72-hour window** — Rows from an API poll include every hourly period whose `[startTime, endTime)` overlaps `(retrieval time, retrieval time + 72 hours]` in UTC, matching “next ~72 hours” when the retrieval happens mid-period.

6. **Single monitored location per process** — The poller reads one `location` from config (or env). The variation endpoint can query any lat/lon that exists in the database (e.g. after you change config and accumulate data).

7. **User-Agent** — A default `User-Agent` is supplied; replace `NWS_USER_AGENT` with a real contact or URL in production, per [NWS API requirements](https://www.weather.gov/documentation/services-web-api).

8. **Persistence** — The default Docker layout expects a **writable volume on `/data`** for SQLite.
