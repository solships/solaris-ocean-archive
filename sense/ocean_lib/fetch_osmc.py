"""Fetch near-real-time ocean observations from NOAA's Observing System
Monitoring Center (OSMC).

Why this exists: 28 of the stations in the original registry were never NDBC
stations at all. The RAMA array in the Indian Ocean, PIRATA in the Atlantic,
the Australian and Mediterranean moorings: all real, all reporting, none of
them served by ndbc.noaa.gov. Six regions therefore reported "the instruments
are silent" when the instruments were fine and we were asking the wrong door.

OSMC aggregates the global GTS feed into one ERDDAP table covering moored
buoys, tropical moored buoys, drifting buoys, ice buoys, floats, gliders,
tide gauges and ships.

The tradeoff, measured 2026-12-14: OSMC ingests in daily batches cutting off
at 23:59 UTC, so observations run 6 to 24 hours behind. It cannot replace
NDBC's 30-minute tick. It is a daily backfill for water NDBC cannot see.
"""

import json
import os
import urllib.parse
from datetime import datetime, timedelta, timezone

from .util import fetch_url_status, log, OK


BASE = "https://osmc.noaa.gov/erddap/tabledap/OSMC_Points.json"

# Surface parameters worth narrating. Deliberately excludes ZTMP/ZSAL, the
# Argo depth profiles, which are ~90% of the rows and are already fetched
# separately through Argovis.
PARAMETERS = ("SST", "WVHT", "WINDSPD", "SLP", "ATMP")

LOOKBACK_HOURS = 30


def _build_url(bbox, hours=LOOKBACK_HOURS):
    """bbox is [lat_min, lat_max, lon_min, lon_max], as stored in the registry."""
    lat0, lat1, lon0, lon1 = bbox
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    cols = "PLATFORM_CODE,platform,parameter,OBSERVATION_VALUE,time"
    parm = urllib.parse.quote(f'~"({"|".join(PARAMETERS)})"', safe="~=")
    return (
        f"{BASE}?{cols}"
        f"&time%3E={since}"
        f"&latitude%3E={lat0}&latitude%3C={lat1}"
        f"&longitude%3E={lon0}&longitude%3C={lon1}"
        f"&parameter={parm}"
    )


def _is_sane_time(t):
    """Reject observations timestamped in the future.

    The GTS feed occasionally carries platforms with a misconfigured clock.
    One of them in the Northwest Pacific reports ~16h ahead, which made the
    region look fresher than any instrument in it actually was. A reading
    from the future is not a fresh reading, it is a broken one.
    """
    try:
        ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return False
    return ts <= datetime.now(timezone.utc) + timedelta(minutes=90)


def fetch_osmc_region(bbox, hours=LOOKBACK_HOURS):
    """Fetch and aggregate OSMC observations for one region.

    Returns a dict, or None if the request failed. An empty region returns a
    dict with platforms=0 rather than None: "nothing is reporting here" is a
    real answer and must not be confused with "the request failed".
    """
    if not bbox or len(bbox) != 4:
        return None

    url = _build_url(bbox, hours)
    text, status = fetch_url_status(url, timeout=120, retries=1)

    if status != OK:
        # ERDDAP answers an empty result set with 404. That is data, not failure.
        if status == "gone":
            return {"platforms": 0, "observations": 0, "metrics": {},
                    "newest": None, "age_hours": None}
        log(f"  OSMC: request failed [{status}]")
        return None

    try:
        table = json.loads(text)["table"]
    except (ValueError, KeyError):
        log("  OSMC: unparseable response")
        return None

    cols = table["columnNames"]
    ci = {c: cols.index(c) for c in cols}
    rows = table["rows"]
    if not rows:
        return {"platforms": 0, "observations": 0, "metrics": {},
                "newest": None, "age_hours": None}

    buckets = {}
    platforms = set()
    kinds = {}
    newest = None
    for r in rows:
        val = r[ci["OBSERVATION_VALUE"]]
        if val is None:
            continue
        buckets.setdefault(r[ci["parameter"]], []).append(val)
        platforms.add(r[ci["PLATFORM_CODE"]])
        kind = r[ci["platform"]]
        kinds[kind] = kinds.get(kind, 0) + 1
        t = r[ci["time"]]
        if _is_sane_time(t) and (newest is None or t > newest):
            newest = t

    metrics = {}
    for parm, vals in buckets.items():
        metrics[parm] = {
            "avg": sum(vals) / len(vals),
            "max": max(vals),
            "min": min(vals),
            "n": len(vals),
        }

    age = None
    if newest:
        try:
            ts = datetime.fromisoformat(newest.replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0
        except ValueError:
            pass

    return {
        "platforms": len(platforms),
        "observations": sum(m["n"] for m in metrics.values()),
        "metrics": metrics,
        "platform_kinds": dict(sorted(kinds.items(), key=lambda x: -x[1])[:4]),
        "newest": newest,
        "age_hours": age,
    }


# --- Persistence -----------------------------------------------------------
# OSMC runs on a 6-hour cadence while the fetcher runs every 30 minutes. For a
# region whose only source is OSMC, not caching the result means 11 runs out of
# 12 report "no instruments in this water", which is false in a new way. The
# reading is kept and reused until it is genuinely too old to stand behind.

CACHE_PATH = os.path.join(
    os.environ.get("SOLARIS_HOME", os.path.expanduser("~/.solaris")),
    "osmc_cache.json")
CACHE_MAX_AGE_HOURS = 24.0


def _load_cache():
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except (IOError, ValueError):
        return {}


def save_osmc(region_id, result):
    """Persist a fresh OSMC result for a region."""
    if not result:
        return
    cache = _load_cache()
    cache[region_id] = result
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(CACHE_PATH, "w") as f:
            json.dump(cache, f, indent=2)
    except IOError:
        log("  OSMC: could not write cache")


def load_osmc(region_id):
    """Return the last stored OSMC result for a region, or None if too old.

    Age is recomputed from the observation timestamp, never from when we
    happened to fetch it. A reading does not get younger by being cached.
    """
    result = _load_cache().get(region_id)
    if not result:
        return None

    newest = result.get("newest")
    if not newest:
        return None
    try:
        ts = datetime.fromisoformat(newest.replace("Z", "+00:00"))
    except ValueError:
        return None

    age = (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0
    if age > CACHE_MAX_AGE_HOURS:
        return None

    result = dict(result)
    result["age_hours"] = age
    result["_from_cache"] = True
    return result
