"""Fetch and parse NDBC buoy real-time data."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .util import fetch_url_status, log, GONE


NDBC_REALTIME_URL = "https://www.ndbc.noaa.gov/data/realtime2/{station}.txt"

# Missing-data sentinel values used by NDBC
MISSING = {"MM", "99.0", "999", "9999.0", "99.00", "999.0"}


def fetch_buoy(station_id):
    """Fetch latest reading from an NDBC buoy station.

    Returns dict of parsed values, or None on failure.
    Keys include: WVHT, DPD, APD, MWD, WSPD, WDIR, GST, PRES, ATMP, WTMP,
                  DEWP, VIS, PTDY, TIDE, plus timestamp fields YY/MM/DD/hh/mm.
    """
    url = NDBC_REALTIME_URL.format(station=station_id)
    text, status = fetch_url_status(url)
    if text is None:
        if status == GONE:
            log(f"  Buoy {station_id}: GONE (404) — should be removed from registry")
        return None

    lines = text.strip().split("\n")
    if len(lines) < 3:
        log(f"  Buoy {station_id}: insufficient data lines")
        return None

    # Line 0: header names (starts with #), Line 1: units, Line 2+: data
    headers = lines[0].replace("#", "").split()
    data_line = lines[2].split()

    if len(headers) != len(data_line):
        log(f"  Buoy {station_id}: header/data length mismatch")
        return None

    record = {"_station": station_id}
    for h, v in zip(headers, data_line):
        if v in MISSING:
            record[h] = None
        else:
            try:
                record[h] = float(v)
            except ValueError:
                record[h] = v

    record["_age_hours"] = _record_age_hours(record)
    return record


def _record_age_hours(record):
    """How old is this reading, in hours? None if it carries no timestamp."""
    try:
        ts = datetime(
            int(record["YY"]), int(record["MM"]), int(record["DD"]),
            int(record["hh"]), int(record["mm"]), tzinfo=timezone.utc,
        )
    except (KeyError, TypeError, ValueError):
        return None
    return (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0


def fetch_buoys(buoy_list, max_workers=16):
    """Fetch data for a list of buoy station entries, concurrently.

    buoy_list: list of dicts with at least 'id' key.
    Returns dict mapping station_id -> parsed data (or None).
    """
    def one(buoy):
        data = fetch_buoy(buoy["id"])
        if data:
            data["_name"] = buoy.get("name", buoy["id"])
            data["_lat"] = buoy.get("lat")
            data["_lon"] = buoy.get("lon")
        return buoy["id"], data

    if not buoy_list:
        return {}

    workers = min(max_workers, len(buoy_list))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        pairs = list(ex.map(one, buoy_list))

    results = dict(pairs)
    got = sum(1 for v in results.values() if v is not None)
    stale = sum(1 for v in results.values()
                if v is not None and (v.get("_age_hours") or 0) > 6)
    log(f"  Buoys: {got}/{len(buoy_list)} reporting"
        + (f", {stale} stale (>6h)" if stale else ""))
    return results


# --- persistence between runs -------------------------------------------
#
# A reading does not stop being true because this minute's run did not ask for
# it. The buoys are on a thirty-minute cadence and the listening loop beats
# every thirty minutes, so any jitter lands a run where nothing is due. Without
# this, such a run handed the translator an empty dict and it published "no
# instruments in this water" over thirty-nine stations that were all reporting:
# the original false-silence bug, arriving by a different road.
#
# Caching here is safe for the same reason it is safe for OSMC. Every record
# carries its own YY/MM/DD/hh/mm, so age is always recomputed from the
# observation, never from when we happened to store it. A cached reading gets
# older on schedule, is excluded from the averages once it passes the
# translator's six-hour staleness line, and is dropped entirely past a day.

CACHE_PATH = os.path.join(
    os.environ.get("SOLARIS_HOME", os.path.expanduser("~/.solaris")),
    "buoy_cache.json")
CACHE_MAX_AGE_HOURS = 24.0


def _load_cache():
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except (IOError, ValueError):
        return {}


def save_buoys(region_id, results):
    """Persist this region's buoy readings for runs where NDBC is not due."""
    if not results:
        return
    cache = _load_cache()
    cache[region_id] = {k: v for k, v in results.items() if v is not None}
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(CACHE_PATH, "w") as f:
            json.dump(cache, f)
    except IOError:
        log("  Buoys: could not write cache")


def load_buoys(region_id):
    """Return the last stored readings for a region, re-aged from their own
    timestamps. Records older than a day are dropped rather than served."""
    stored = _load_cache().get(region_id) or {}
    out = {}
    for sid, record in stored.items():
        if not record:
            continue
        age = _record_age_hours(record)
        if age is None or age > CACHE_MAX_AGE_HOURS:
            continue
        record = dict(record)
        record["_age_hours"] = age
        record["_from_cache"] = True
        out[sid] = record
    if out:
        freshest = min(v["_age_hours"] for v in out.values())
        log(f"  Buoys: not due; reusing {len(out)} stored readings "
            f"(freshest {freshest:.1f}h old)")
    return out


def buoy_timestamp(record):
    """Extract UTC timestamp string from a buoy record."""
    if record is None:
        return None
    yr = record.get("YY")
    mo = record.get("MM")
    dy = record.get("DD")
    hr = record.get("hh")
    mn = record.get("mm")
    if all(v is not None for v in [yr, mo, dy, hr, mn]):
        return f"{int(yr)}-{int(mo):02d}-{int(dy):02d} {int(hr):02d}:{int(mn):02d} UTC"
    return None
