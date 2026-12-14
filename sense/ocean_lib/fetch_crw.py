"""Fetch NOAA Coral Reef Watch — thermal stress at named reefs.

Two products per reef:
  - Degree Heating Weeks (DHW): accumulated heat stress in °C·weeks
  - Bleaching Alert Area (BAA): 0-4 scale
    0 = No Stress
    1 = Watch (SST anomaly > 0°C)
    2 = Warning (Hotspot >= 1°C)
    3 = Alert Level 1 (DHW >= 4, significant bleaching likely)
    4 = Alert Level 2 (DHW >= 8, severe bleaching + mortality likely)

Uses ERDDAP griddap at coastwatch.noaa.gov. No auth.

Citation: NOAA Coral Reef Watch Program.
"""

import json
import os
from .util import fetch_json, log


CRW_ERDDAP = "https://coastwatch.noaa.gov/erddap"

# Verified dataset IDs (July 2026)
DHW_DATASET = "noaacrwdhwDaily"
BAA_DATASET = "noaacrwbaa7dDaily"


def _erddap_point(dataset, variable, lat, lon):
    """Build an ERDDAP griddap URL for a single lat/lon at the latest time."""
    return (
        f"{CRW_ERDDAP}/griddap/{dataset}.json"
        f"?{variable}[(last)][({lat}):({lat})][({lon}):({lon})]"
    )


def _parse_single_value(data, var_name):
    """Extract the scalar value from a griddap response.

    Response shape: {"table":{"columnNames":[...],"rows":[[time,lat,lon,val]]}}
    """
    try:
        table = data.get("table", {})
        rows = table.get("rows", [])
        cols = table.get("columnNames", [])
        if not rows or not cols:
            return None, None
        row = rows[0]
        record = dict(zip(cols, row))
        val = record.get(var_name)
        time_str = record.get("time")
        return val, time_str
    except (KeyError, IndexError, TypeError):
        return None, None


BAA_LEVEL_NAMES = {
    0: "no stress",
    1: "watch",
    2: "warning",
    3: "alert level 1 · significant bleaching likely",
    4: "alert level 2 · severe bleaching and mortality likely",
}


def fetch_crw_for_reef(reef):
    """Fetch DHW and BAA for one reef.

    reef: dict with 'id', 'name', 'lat', 'lon'.
    Returns dict with reef info + measurements, or None on failure.
    """
    lat = reef["lat"]
    lon = reef["lon"]

    # Fetch DHW
    dhw_url = _erddap_point(DHW_DATASET, "degree_heating_week", lat, lon)
    dhw_data = fetch_json(dhw_url, timeout=30)
    dhw_val, dhw_time = _parse_single_value(dhw_data, "degree_heating_week") if dhw_data else (None, None)

    # Fetch BAA
    baa_url = _erddap_point(BAA_DATASET, "bleaching_alert_area", lat, lon)
    baa_data = fetch_json(baa_url, timeout=30)
    baa_val, baa_time = _parse_single_value(baa_data, "bleaching_alert_area") if baa_data else (None, None)

    if dhw_val is None and baa_val is None:
        return None

    baa_int = int(baa_val) if baa_val is not None else None
    return {
        "id": reef["id"],
        "name": reef["name"],
        "lat": lat,
        "lon": lon,
        "dhw": round(float(dhw_val), 2) if dhw_val is not None else None,
        "dhw_time": dhw_time,
        "baa": baa_int,
        "baa_name": BAA_LEVEL_NAMES.get(baa_int) if baa_int is not None else None,
        "baa_time": baa_time,
    }


def fetch_crw(reefs_path=None):
    """Fetch Coral Reef Watch data for all reefs in the registry.

    Returns list of reef result dicts.
    """
    if reefs_path is None:
        reefs_path = os.environ.get("SOLARIS_REEFS") or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reefs.json")
        if not os.path.exists(reefs_path):
            reefs_path = os.path.expanduser("~/.solaris/reefs.json")
    if not os.path.exists(reefs_path):
        log(f"  Reef registry not found at {reefs_path}")
        return []

    with open(reefs_path) as f:
        registry = json.load(f)

    reefs = registry.get("reefs", [])
    log(f"  Fetching Coral Reef Watch data for {len(reefs)} reefs...")

    results = []
    for reef in reefs:
        r = fetch_crw_for_reef(reef)
        if r is not None:
            results.append(r)

    log(f"  {len(results)}/{len(reefs)} reefs reported")
    return results


def describe_reef(reef_entry):
    """Translate a reef entry into a felt one-line description."""
    if not reef_entry:
        return None
    name = reef_entry.get("name", "?")
    dhw = reef_entry.get("dhw")
    baa = reef_entry.get("baa")
    baa_name = reef_entry.get("baa_name") or "?"
    parts = []
    if dhw is not None:
        parts.append(f"DHW {dhw:.1f}")
    if baa is not None:
        parts.append(f"BAA {baa} · {baa_name}")
    if not parts:
        return None
    return f"{name}: {' · '.join(parts)}"


def summarize_reefs(reef_entries):
    """Summarize the state of all reefs — highest-stress ones first.

    Returns a list of description lines.
    """
    if not reef_entries:
        return []
    # Sort by BAA descending, then DHW descending
    sorted_entries = sorted(
        reef_entries,
        key=lambda r: (
            -(r.get("baa") if r.get("baa") is not None else -1),
            -(r.get("dhw") if r.get("dhw") is not None else -1),
        ),
    )
    lines = []
    for entry in sorted_entries:
        line = describe_reef(entry)
        if line:
            lines.append(line)
    return lines
