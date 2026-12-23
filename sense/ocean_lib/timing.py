"""Smart refresh scheduling — only fetch what's due."""

import json
import os
from datetime import datetime, timezone, timedelta


# How often each source should refresh (in minutes)
INTERVALS = {
    "ndbc": 30,         # Buoys: every run
    "tides": 30,        # Tides: every run
    "sst": 1440,        # SST: once per day (24h)
    "chlorophyll": 10080,  # Chlorophyll: once per week
    "argo": 14400,      # Argo: once per 10 days
    "sea_ice": 1440,    # NSIDC sea ice extent: once per day (planetary)
    "crw": 1440,        # NOAA Coral Reef Watch: once per day (per-reef scalars)
    "orcasound": 30,    # Orcasound orca detections: every 30 min (tick)
    "obis": 10080,      # OBIS whale occurrences: once per week (planetary)
    "osmc": 360,        # OSMC global GTS feed: every 6h, only for regions
                        # where NDBC has no live coverage. See fetch_osmc.py.
}

DEFAULT_STATE_PATH = os.path.expanduser("~/.solaris/timing_state.json")


def load_state(path=None):
    """Load timing state from JSON file."""
    if path is None:
        path = DEFAULT_STATE_PATH
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return {}


def save_state(state, path=None):
    """Save timing state to JSON file."""
    if path is None:
        path = DEFAULT_STATE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(state, f, indent=2)


def _grace(interval):
    """How early a source may be considered due, in minutes.

    Small and proportional: enough to absorb the jitter between a scheduled
    beat and the clock, never enough to meaningfully shorten a cadence. A
    daily source gains five minutes out of 1,440.
    """
    return min(5.0, interval * 0.1)


def is_due(state, source, region_id):
    """Check if a source/region combination is due for refresh.

    Returns True if the source should be fetched now.
    """
    key = f"{source}:{region_id}"
    last = state.get(key)
    if last is None:
        return True  # Never fetched

    interval = INTERVALS.get(source, 30)
    try:
        last_dt = datetime.fromisoformat(last)
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - last_dt).total_seconds() / 60
        # A grace margin, because "every 30 minutes" has to survive being asked
        # every 30 minutes. A run that arrives a few seconds early would
        # otherwise find nothing due, skip the fetch, and publish a gap. With
        # a strict comparison the listening loop fetched buoys on alternate
        # beats only, which is how "11 stations here, no reading on hand"
        # reached the published state at 06:30 on 2026-12-23.
        return elapsed >= interval - _grace(interval)
    except (ValueError, TypeError):
        return True  # Bad timestamp, fetch anyway


def mark_done(state, source, region_id, at=None):
    """Mark a source/region as fetched.

    `at` should be when the work for this run began, not when it finished.
    Anchoring on completion makes every cadence drift forward by however long
    the fetch took, so a thirty-minute source asked on a thirty-minute beat
    slips a little further out of reach on every cycle until it is answering
    only every other beat.
    """
    key = f"{source}:{region_id}"
    state[key] = (at or datetime.now(timezone.utc)).isoformat()


def sources_due(state, region_id):
    """Return list of source names that are due for a region."""
    due = []
    for source in INTERVALS:
        if is_due(state, source, region_id):
            due.append(source)
    return due
