"""Export the database to CSV shards, and rebuild it from them.

CSV is the canonical stored form, not SQLite. A binary database recommitted
every night would add a fresh multi-megabyte blob to git history on every run.
Sharded CSV changes only where data changed, stays readable without any tool,
and lets anyone use the archive with no SQLite at all.

  data/daily/<region_id>/<year>.csv    one file per region-year
  data/sea_ice.csv                     the whole 1978 to present record

`ocean.sqlite` is derived. Delete it and run `python3 build/csv_io.py load`
to rebuild it from the shards.
"""

import csv
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "..", "data", "ocean.sqlite")
DAILY_DIR = os.path.join(HERE, "..", "data", "daily")
ICE_CSV = os.path.join(HERE, "..", "data", "sea_ice.csv")
LOG_CSV = os.path.join(HERE, "..", "data", "build_log.csv")

DAILY_COLS = ["day", "region_id", "parameter", "n", "platforms", "avg", "min",
              "max", "p10", "p50", "p90", "n_rejected", "source", "provenance",
              "built_at"]
ICE_COLS = ["day", "hemisphere", "extent_m_km2", "doy", "clim_1991_2020",
            "anomaly", "source", "provenance", "built_at"]
# Without this the scheduled backfill has no memory of what it already
# fetched and starts from zero every night.
LOG_COLS = ["region_id", "year", "month", "status", "rows", "obs", "rejected",
            "seconds", "built_at"]


def export():
    db = sqlite3.connect(DB)
    pairs = db.execute("""
        SELECT DISTINCT region_id, substr(day,1,4) FROM daily_region
        ORDER BY region_id, 2""").fetchall()
    written = 0
    for region, year in pairs:
        rows = db.execute(f"""
            SELECT {','.join(DAILY_COLS)} FROM daily_region
            WHERE region_id=? AND substr(day,1,4)=? ORDER BY day, parameter""",
            (region, year)).fetchall()
        d = os.path.join(DAILY_DIR, region)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f"{year}.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(DAILY_COLS)
            w.writerows(rows)
        written += 1
    print(f"exported {written} region-year shards")

    ice = db.execute(f"SELECT {','.join(ICE_COLS)} FROM sea_ice ORDER BY day, hemisphere").fetchall()
    if ice:
        os.makedirs(os.path.dirname(ICE_CSV), exist_ok=True)
        with open(ICE_CSV, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(ICE_COLS)
            w.writerows(ice)
        print(f"exported {len(ice):,} sea ice rows")

    log = db.execute(f"SELECT {','.join(LOG_COLS)} FROM build_log "
                     f"WHERE status='ok' ORDER BY region_id, year, month").fetchall()
    with open(LOG_CSV, "w", newline="") as f:
        w = csv.writer(f); w.writerow(LOG_COLS); w.writerows(log)
    print(f"exported {len(log)} completed region-months")


def load():
    sys.path.insert(0, HERE)
    from backfill_osmc import connect
    db = connect(DB)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sea_ice (
        day TEXT NOT NULL, hemisphere TEXT NOT NULL, extent_m_km2 REAL NOT NULL,
        doy INTEGER NOT NULL, clim_1991_2020 REAL, anomaly REAL,
        source TEXT NOT NULL, provenance TEXT NOT NULL, built_at TEXT NOT NULL,
        PRIMARY KEY (day, hemisphere));""")

    n = 0
    for root, _dirs, files in os.walk(DAILY_DIR):
        for fn in sorted(files):
            if not fn.endswith(".csv"):
                continue
            with open(os.path.join(root, fn), newline="") as f:
                rows = list(csv.reader(f))[1:]
            db.executemany(
                f"INSERT OR REPLACE INTO daily_region VALUES ({','.join('?'*len(DAILY_COLS))})",
                rows)
            n += len(rows)
    if os.path.exists(LOG_CSV):
        with open(LOG_CSV, newline="") as f:
            rows = list(csv.reader(f))[1:]
        db.executemany(
            f"INSERT OR REPLACE INTO build_log VALUES ({','.join('?'*len(LOG_COLS))})", rows)
        n += len(rows)
    if os.path.exists(ICE_CSV):
        with open(ICE_CSV, newline="") as f:
            rows = list(csv.reader(f))[1:]
        db.executemany(
            f"INSERT OR REPLACE INTO sea_ice VALUES ({','.join('?'*len(ICE_COLS))})", rows)
        n += len(rows)
    db.commit()
    print(f"loaded {n:,} rows into {os.path.relpath(DB)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "export"
    {"export": export, "load": load}[cmd]()
