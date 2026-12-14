"""Daily Arctic and Antarctic sea ice extent, 1978 to present, from the
NSIDC Sea Ice Index (G02135).

This is the longest continuous record in the archive by a wide margin. Two
numbers a day for roughly 48 years, and between them they describe the single
clearest signal of what is happening to the planet. It is also the cheapest
thing here to fetch: two CSV files.

Climatology is computed from 1991 to 2020, the current WMO standard normal
period, so any day can be stated as an anomaly against what that day of the
year used to look like.
"""

import os
import sqlite3
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

UA = {"User-Agent": "solaris-ocean-archive/1.0 (github.com/solships/solaris-ocean-archive)"}
URLS = {
    "arctic": "https://noaadata.apps.nsidc.org/NOAA/G02135/north/daily/data/N_seaice_extent_daily_v4.0.csv",
    "antarctic": "https://noaadata.apps.nsidc.org/NOAA/G02135/south/daily/data/S_seaice_extent_daily_v4.0.csv",
}

CLIMATOLOGY = (1991, 2020)

SCHEMA = """
CREATE TABLE IF NOT EXISTS sea_ice (
    day            TEXT NOT NULL,
    hemisphere     TEXT NOT NULL,
    extent_m_km2   REAL NOT NULL,
    doy            INTEGER NOT NULL,
    clim_1991_2020 REAL,
    anomaly        REAL,
    source         TEXT NOT NULL,
    provenance     TEXT NOT NULL,
    built_at       TEXT NOT NULL,
    PRIMARY KEY (day, hemisphere)
);
CREATE INDEX IF NOT EXISTS idx_ice_hemi_day ON sea_ice(hemisphere, day);
"""


def parse(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        text = r.read().decode("utf-8", "replace")

    out = []
    for line in text.splitlines()[2:]:          # row 0 header, row 1 units
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
            extent = float(parts[3])
        except ValueError:
            continue
        if extent <= 0:                          # missing-data sentinel
            continue
        day = f"{y:04d}-{m:02d}-{d:02d}"
        try:
            doy = datetime(y, m, d).timetuple().tm_yday
        except ValueError:
            continue
        out.append((day, extent, doy))
    return out


def main():
    db_path = os.path.join(os.path.dirname(__file__), "..", "data", "ocean.sqlite")
    db = sqlite3.connect(db_path, timeout=60)
    db.executescript(SCHEMA)
    built = datetime.now(timezone.utc).isoformat()

    for hemi, url in URLS.items():
        rows = parse(url)
        print(f"{hemi}: {len(rows):,} days, {rows[0][0]} to {rows[-1][0]}")

        # day-of-year climatology over the standard normal period
        by_doy = defaultdict(list)
        for day, extent, doy in rows:
            if CLIMATOLOGY[0] <= int(day[:4]) <= CLIMATOLOGY[1]:
                by_doy[doy].append(extent)
        clim = {d: sum(v) / len(v) for d, v in by_doy.items()}

        payload = []
        for day, extent, doy in rows:
            c = clim.get(doy)
            payload.append((day, hemi, extent, doy, c,
                            round(extent - c, 4) if c is not None else None,
                            "nsidc_g02135", "published_record", built))
        db.executemany(
            "INSERT OR REPLACE INTO sea_ice VALUES (?,?,?,?,?,?,?,?,?)", payload)
        db.commit()

        latest = payload[-1]
        print(f"  latest {latest[0]}: {latest[2]:.3f} M km²"
              + (f", anomaly {latest[5]:+.3f} vs 1991-2020" if latest[5] is not None else ""))

    n = db.execute("SELECT COUNT(*) FROM sea_ice").fetchone()[0]
    span = db.execute("SELECT MIN(day), MAX(day) FROM sea_ice").fetchone()
    print(f"\nsea_ice: {n:,} rows, {span[0]} to {span[1]}")


if __name__ == "__main__":
    main()
