import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_parent_dir(database_path: str) -> None:
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS forecast_observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lat TEXT NOT NULL,
            lon TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            forecast_hour_utc TEXT NOT NULL,
            temperature REAL NOT NULL,
            temperature_unit TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_forecast_lookup
        ON forecast_observations (lat, lon, forecast_hour_utc);
        """
    )
    conn.commit()


@contextmanager
def connect(database_path: str):
    ensure_parent_dir(database_path)
    conn = sqlite3.connect(database_path, check_same_thread=False)
    try:
        init_db(conn)
        yield conn
    finally:
        conn.close()


def insert_observations(
    conn: sqlite3.Connection,
    *,
    lat: str,
    lon: str,
    retrieved_at: datetime,
    rows: list[tuple[datetime, float, str]],
) -> None:
    retrieved_iso = retrieved_at.astimezone(timezone.utc).isoformat()
    conn.executemany(
        """
        INSERT INTO forecast_observations
          (lat, lon, retrieved_at, forecast_hour_utc, temperature, temperature_unit)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                lat,
                lon,
                retrieved_iso,
                fh.astimezone(timezone.utc).replace(microsecond=0).isoformat(),
                temp,
                unit,
            )
            for fh, temp, unit in rows
        ],
    )
    conn.commit()


def query_min_max_for_hour(
    conn: sqlite3.Connection,
    *,
    lat: str,
    lon: str,
    forecast_hour_start_utc: datetime,
) -> tuple[float | None, float | None, str | None, int]:
    """Return min temp, max temp, unit (if any), and row count."""
    key = forecast_hour_start_utc.astimezone(timezone.utc).replace(
        microsecond=0
    ).isoformat()
    cur = conn.execute(
        """
        SELECT MIN(temperature), MAX(temperature), MAX(temperature_unit), COUNT(*)
        FROM forecast_observations
        WHERE lat = ? AND lon = ? AND forecast_hour_utc = ?
        """,
        (lat, lon, key),
    )
    row = cur.fetchone()
    if not row or row[3] == 0:
        return None, None, None, 0
    return row[0], row[1], row[2], int(row[3])
