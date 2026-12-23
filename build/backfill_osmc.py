"""Reconstruct daily ocean state for every SOLARIS region from the NOAA
Observing System Monitoring Center archive.

Why this exists: for 164 recorded days, seven of thirteen regions held not one
number. The instruments were reporting the whole time. We were asking NDBC for
moorings NDBC does not serve, writing down silence when nobody answered, and
calling it quiet. This goes back and asks the right door for every one of those
days.

Nothing here is modelled, interpolated or inferred. Every row is an aggregate
of observations that were actually taken, by instruments that were actually in
that water, on that day. Rows are marked as reconstructed so they can never be
mistaken for days SOLARIS witnessed live.

Resumable: completed region-months are recorded in the database, so an
interrupted run picks up where it stopped.
"""

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

BASE = "https://osmc.noaa.gov/erddap/tabledap/OSMC_Points.csv"
UA = {"User-Agent": "solaris-ocean-archive/1.0 (github.com/solships/solaris-ocean-archive)"}

PARAMETERS = ("SST", "WVHT", "WINDSPD", "SLP", "ATMP", "SSS")

# Physical sanity bounds. The raw GTS feed carries platforms with failed or
# misconfigured sensors: a June reading of -2.8 C turned up in the tropical
# Indian Ocean. Anything outside these is dropped and counted, never silently.
BOUNDS = {
    "SST": (-2.5, 40.0),       # seawater freezes near -1.8 C
    "WVHT": (0.0, 30.0),       # the largest reliably measured waves
    "WINDSPD": (0.0, 75.0),    # m/s; 99 is a missing-data sentinel
    "SLP": (850.0, 1100.0),    # hPa
    "ATMP": (-70.0, 60.0),     # C
    "SSS": (0.0, 45.0),        # practical salinity units
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_region (
    day         TEXT NOT NULL,
    region_id   TEXT NOT NULL,
    parameter   TEXT NOT NULL,
    n           INTEGER NOT NULL,
    platforms   INTEGER NOT NULL,
    avg         REAL,
    min         REAL,
    max         REAL,
    p10         REAL,
    p50         REAL,
    p90         REAL,
    n_rejected  INTEGER NOT NULL DEFAULT 0,
    source      TEXT NOT NULL,
    provenance  TEXT NOT NULL,
    built_at    TEXT NOT NULL,
    PRIMARY KEY (day, region_id, parameter)
);
CREATE INDEX IF NOT EXISTS idx_region_param_day ON daily_region(region_id, parameter, day);
CREATE INDEX IF NOT EXISTS idx_day ON daily_region(day);

CREATE TABLE IF NOT EXISTS region (
    region_id TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    lat_min   REAL, lat_max REAL, lon_min REAL, lon_max REAL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS build_log (
    region_id  TEXT NOT NULL,
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL,
    status     TEXT NOT NULL,
    rows       INTEGER,
    obs        INTEGER,
    rejected   INTEGER,
    seconds    REAL,
    built_at   TEXT,
    PRIMARY KEY (region_id, year, month)
);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=60)
    db.executescript(SCHEMA)
    db.execute("PRAGMA journal_mode=WAL")
    return db


def month_bounds(y, m):
    return (y, m, y + (m // 12), (m % 12) + 1)


def build_url(bbox, t_start, t_end):
    lat0, lat1, lon0, lon1 = bbox
    parm = "~%22(" + "%7C".join(PARAMETERS) + ")%22"
    return (
        f"{BASE}?PLATFORM_CODE,parameter,OBSERVATION_VALUE,time"
        # Half-open: >= start, < end. With <= on the upper bound each window
        # re-fetched its boundary instant and a month's second window reached
        # one instant into the next month, so the archive grew first-of-month
        # days built from a handful of observations instead of a full day.
        f"&time%3E={t_start}"
        f"&time%3C{t_end}"
        f"&latitude%3E={lat0}&latitude%3C={lat1}"
        f"&longitude%3E={lon0}&longitude%3C={lon1}"
        f"&parameter={parm}"
    )


def pct(sorted_vals, q):
    if not sorted_vals:
        return None
    i = int(round(q * (len(sorted_vals) - 1)))
    return sorted_vals[i]


def _windows(y, m):
    """Half-month windows, half-open. One request per calendar month arrived
    truncated under concurrency for the larger regions, so the unit of
    transfer is smaller than the unit of work. The two windows meet at the
    16th and neither includes the first instant of the next month."""
    y1, m1 = (y + (m // 12), (m % 12) + 1)
    return [
        (f"{y}-{m:02d}-01T00:00:00Z", f"{y}-{m:02d}-16T00:00:00Z"),
        (f"{y}-{m:02d}-16T00:00:00Z", f"{y1}-{m1:02d}-01T00:00:00Z"),
    ]


def _get(url, retries=4):
    """Fetch one window. Returns the body, or None when ERDDAP has PROVED the
    window holds nothing.

    A 404 is not by itself evidence of absence. ERDDAP answers 404 both for a
    query that genuinely matched no rows and for a query it is refusing, and
    the two were once treated as the same thing here. On 2026-12-16, between
    15:39 and 15:47 UTC, it refused for eight minutes. This script recorded 402
    region-months as successfully built and empty, four whole regions among
    them, and the resume logic then skipped them forever. The Southern Ocean
    and the Indian Ocean held not one number for nine years of record, and the
    build log said ok.

    Only the body's "nRows = 0" is proof. Everything else is a failure: retry
    it, then raise, so a month is never marked done on an assumption.
    """
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(
                    urllib.request.Request(url, headers=UA), timeout=900) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                body = e.read().decode("utf-8", "replace")
                if "nRows = 0" in body:
                    return None                     # proven empty
                last = f"HTTP 404 without nRows=0: {body.strip()[:200]}"
            else:
                last = f"HTTP {e.code}"
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < retries - 1:
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(last or "fetch failed")


def fetch_month(region_id, bbox, y, m, retries=4):
    """Returns (rows, n_obs, n_rejected, seconds, status) or raises.

    status is "ok" when the month holds data and "empty" when every window in
    it came back proven empty. A refusal does not return; it raises, so the
    caller cannot mistake it for an answer.
    """
    t0 = time.time()
    raw = b""
    for t_start, t_end in _windows(y, m):
        chunk = _get(build_url(bbox, t_start, t_end), retries=retries)
        if not chunk:
            continue
        if raw:
            # drop the header and units rows of subsequent windows
            nl = chunk.find(b"\n", chunk.find(b"\n") + 1)
            chunk = chunk[nl + 1:] if nl != -1 else b""
        raw += chunk
    if not raw.strip():
        return [], 0, 0, time.time() - t0, "empty"

    # ERDDAP CSV: line 0 column names, line 1 units, then data. Roughly half
    # the bytes of the JSON encoding for the same query.
    import csv as _csv
    import io as _io
    reader = _csv.reader(_io.StringIO(raw.decode("utf-8", "replace")))
    try:
        header = next(reader)
        next(reader)  # units row
    except StopIteration:
        return [], 0, 0, time.time() - t0, "empty"
    ci = {c: header.index(c) for c in header}

    vals = defaultdict(list)
    plats = defaultdict(set)
    rejected = defaultdict(int)
    n_obs = 0

    now = datetime.now(timezone.utc)
    for r in reader:
        if len(r) < len(header):
            continue
        try:
            v = float(r[ci["OBSERVATION_VALUE"]])
        except (ValueError, TypeError):
            continue
        t = r[ci["time"]]
        if not t or len(t) < 10:
            continue
        day = t[:10]
        # reject observations stamped in the future
        if day > now.strftime("%Y-%m-%d"):
            continue
        p = r[ci["parameter"]]
        n_obs += 1
        lo, hi = BOUNDS.get(p, (float("-inf"), float("inf")))
        if not (lo <= v <= hi):
            rejected[(day, p)] += 1
            continue
        vals[(day, p)].append(v)
        plats[(day, p)].add(r[ci["PLATFORM_CODE"]])

    built = now.isoformat()
    rows = []
    for (day, p), vs in vals.items():
        vs.sort()
        rows.append((
            day, region_id, p, len(vs), len(plats[(day, p)]),
            round(sum(vs) / len(vs), 4), vs[0], vs[-1],
            pct(vs, 0.10), pct(vs, 0.50), pct(vs, 0.90),
            rejected.get((day, p), 0),
            "osmc", "archive_backfill", built,
        ))
    return (rows, n_obs, sum(rejected.values()), time.time() - t0,
            "ok" if rows else "empty")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(os.path.dirname(__file__), "..", "data", "ocean.sqlite"))
    ap.add_argument("--registry", default=os.path.expanduser("~/.solaris/ocean_stations.json"))
    ap.add_argument("--start-year", type=int, default=2018)
    ap.add_argument("--end-year", type=int, default=datetime.now(timezone.utc).year)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0,
                    help="stop after this many region-months (0 = no limit). "
                         "Keeps a scheduled run inside its time budget; the job "
                         "is resumable so the next run continues.")
    ap.add_argument("--max-minutes", type=float, default=0,
                    help="stop launching new work after this long (0 = no limit)")
    args = ap.parse_args()

    db = connect(args.db)
    reg = json.load(open(args.registry))

    for r in reg["regions"]:
        bb = (r.get("argovis") or {}).get("bbox")
        if not bb:
            continue
        db.execute(
            "INSERT OR REPLACE INTO region VALUES (?,?,?,?,?,?,?)",
            (r["id"], r["name"], bb[0], bb[1], bb[2], bb[3], r.get("description", "")),
        )
    db.commit()

    # A month counts as done only when it was answered: rows written, or
    # emptiness proven. Anything else is retried. Status 'ok' with zero rows
    # is the old ambiguous marker and is deliberately NOT treated as done.
    done = {(a, b, c) for a, b, c in db.execute(
        "SELECT region_id, year, month FROM build_log "
        "WHERE status = 'empty' OR (status = 'ok' AND rows > 0)")}

    jobs = []
    now = datetime.now(timezone.utc)
    for r in reg["regions"]:
        bb = (r.get("argovis") or {}).get("bbox")
        if not bb:
            continue
        for y in range(args.start_year, args.end_year + 1):
            for m in range(1, 13):
                if y == now.year and m > now.month:
                    continue
                if (r["id"], y, m) in done:
                    continue
                jobs.append((r["id"], bb, y, m))

    total_outstanding = len(jobs)
    if args.limit:
        jobs = jobs[:args.limit]
    print(f"{total_outstanding} region-months outstanding ({len(done)} already done); "
          f"attempting {len(jobs)} this run with {args.workers} workers", flush=True)
    t_start = time.time()
    ok = empty = failed = total_rows = 0

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(fetch_month, rid, bb, y, m): (rid, y, m)
                for rid, bb, y, m in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            rid, y, m = futs[fut]
            try:
                rows, n_obs, rej, secs, status = fut.result()
                db.executemany(
                    "INSERT OR REPLACE INTO daily_region VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                db.execute("INSERT OR REPLACE INTO build_log VALUES (?,?,?,?,?,?,?,?,?)",
                           (rid, y, m, status, len(rows), n_obs, rej, round(secs, 1),
                            datetime.now(timezone.utc).isoformat()))
                db.commit()
                if status == "empty":
                    empty += 1
                else:
                    ok += 1
                total_rows += len(rows)
            except Exception as e:
                db.execute("INSERT OR REPLACE INTO build_log VALUES (?,?,?,?,?,?,?,?,?)",
                           (rid, y, m, f"error: {type(e).__name__}", 0, 0, 0, 0,
                            datetime.now(timezone.utc).isoformat()))
                db.commit()
                failed += 1

            if args.max_minutes and (time.time() - t_start) / 60 > args.max_minutes:
                print(f"  time budget reached; stopping. Resumable.", flush=True)
                for f in futs:
                    f.cancel()
                break

            if i % 10 == 0 or i == len(futs):
                el = time.time() - t_start
                rate = i / el if el else 0
                eta = (len(futs) - i) / rate / 60 if rate else 0
                print(f"  [{i}/{len(futs)}] ok={ok} empty={empty} failed={failed} "
                      f"rows={total_rows:,} elapsed={el/60:.0f}m eta={eta:.0f}m", flush=True)

    print(f"\ndone: {ok} with data, {empty} proven empty, {failed} failed, "
          f"{total_rows:,} daily rows", flush=True)
    n = db.execute("SELECT COUNT(*) FROM daily_region").fetchone()[0]
    span = db.execute("SELECT MIN(day), MAX(day) FROM daily_region").fetchone()
    print(f"database: {n:,} rows, {span[0]} to {span[1]}", flush=True)


if __name__ == "__main__":
    main()
