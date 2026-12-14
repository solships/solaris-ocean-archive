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
        return elapsed >= interval
    except (ValueError, TypeError):
        return True  # Bad timestamp, fetch anyway


def mark_done(state, source, region_id):
    """Mark a source/region as just fetched."""
    key = f"{source}:{region_id}"
    state[key] = datetime.now(timezone.utc).isoformat()


def sources_due(state, region_id):
    """Return list of source names that are due for a region."""
    due = []
    for source in INTERVALS:
        if is_due(state, source, region_id):
            due.append(source)
    return due
