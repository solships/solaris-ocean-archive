"""Fetch whale occurrence rollups from OBIS (Ocean Biodiversity Information System).

Global species occurrence database. Query by species + geometry + date range.
Weekly cadence — not per-tick.

API: https://api.obis.org/v3/
No auth. JSON.

License: CC0 / CC-BY per dataset. Cite OBIS.
"""

from datetime import datetime, timezone, timedelta
import urllib.parse

from .util import fetch_json, log


OBIS_BASE = "https://api.obis.org/v3"

# Whales we care about, by scientific name
WHALE_SPECIES = {
    "humpback": "Megaptera novaeangliae",
    "blue": "Balaenoptera musculus",
    "sperm": "Physeter macrocephalus",
    "north_atlantic_right": "Eubalaena glacialis",
    "gray": "Eschrichtius robustus",
    "fin": "Balaenoptera physalus",
    "minke": "Balaenoptera acutorostrata",
    "orca": "Orcinus orca",
}


# Rough bounding boxes per ocean region (WKT polygons)
# Format: (S, N, W, E)
REGION_BBOXES = {
    "northeast_pacific": (30, 60, -160, -115),
    "northwest_pacific": (30, 60, 140, -170),   # wraps antimeridian; handled below
    "tropical_pacific": (-15, 15, -180, -90),
    "north_atlantic": (30, 65, -75, -10),
    "tropical_atlantic": (-15, 25, -60, 15),
    "south_atlantic": (-50, -15, -50, 15),
    "indian_ocean": (-40, 25, 40, 110),
    "southern_ocean": (-70, -50, -180, 180),
    "arctic_bering": (55, 80, -180, 0),
    "mediterranean": (30, 46, -6, 36),
}


def _bbox_to_wkt(s, n, w, e):
    """Convert a lat/lon bounding box to WKT polygon string.

    Returns a POLYGON string. Handles antimeridian wrap.
    """
    if w > e:
        # Antimeridian crossing: use two boxes joined
        # Simplification: use the eastern half only for now
        w = -180
    # POLYGON((lon lat, lon lat, ...))
    coords = [
        (w, s), (e, s), (e, n), (w, n), (w, s)
    ]
    coord_str = ", ".join(f"{lon} {lat}" for lon, lat in coords)
    return f"POLYGON(({coord_str}))"


def fetch_occurrences(scientific_name, wkt, start_date, end_date):
    """Return the number of occurrences of a species in a region during a window.

    Returns int or None on failure.
    """
    params = {
        "scientificname": scientific_name,
        "geometry": wkt,
        "startdate": start_date,
        "enddate": end_date,
        "size": "1",   # just want the total count from metadata
    }
    url = f"{OBIS_BASE}/occurrence?{urllib.parse.urlencode(params)}"
    data = fetch_json(url, timeout=45)
    if data is None:
        return None
    if isinstance(data, dict):
        return data.get("total")
    return None


def fetch_obis(lookback_days=90):
    """Fetch whale occurrence counts for the last N days across all species and regions.

    Returns dict:
      {
        "lookback_days": int,
        "start_date": "YYYY-MM-DD",
        "end_date": "YYYY-MM-DD",
        "by_region": {region_id: {species_key: count, ...}, ...},
        "totals_by_species": {species_key: total_count, ...},
      }
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=lookback_days)
    start_str = start.strftime("%Y-%m-%d")
    end_str = now.strftime("%Y-%m-%d")

    log(f"  Fetching OBIS whale occurrences ({start_str} → {end_str})...")

    by_region = {}
    totals = {k: 0 for k in WHALE_SPECIES}

    for region_id, bbox in REGION_BBOXES.items():
        wkt = _bbox_to_wkt(*bbox)
        region_counts = {}
        for species_key, sci_name in WHALE_SPECIES.items():
            count = fetch_occurrences(sci_name, wkt, start_str, end_str)
            if count is not None:
                region_counts[species_key] = count
                totals[species_key] += count
        if region_counts:
            by_region[region_id] = region_counts
            n_species = sum(1 for v in region_counts.values() if v > 0)
            log(f"    {region_id}: {n_species} whale species observed")

    return {
        "lookback_days": lookback_days,
        "start_date": start_str,
        "end_date": end_str,
        "by_region": by_region,
        "totals_by_species": totals,
    }


def describe_obis_region(region_id, region_data):
    """Return a felt one-line description of whale activity in one region."""
    if not region_data:
        return None
    active = [
        (species, count) for species, count in region_data.items() if count > 0
    ]
    if not active:
        return None
    active.sort(key=lambda x: -x[1])
    parts = [f"{species.replace('_', ' ')} ({count})" for species, count in active[:3]]
    return f"Whales observed (90d): {', '.join(parts)}"


def describe_obis_summary(entry):
    """Return a global one-line summary of whale activity."""
    if not entry:
        return None
    totals = entry.get("totals_by_species", {})
    non_zero = [(s, c) for s, c in totals.items() if c > 0]
    if not non_zero:
        return None
    non_zero.sort(key=lambda x: -x[1])
    n_species = len(non_zero)
    top_species = non_zero[0][0].replace("_", " ")
    top_count = non_zero[0][1]
    return (
        f"{n_species} whale species reported globally in the last "
        f"{entry.get('lookback_days', 90)} days; "
        f"most-observed: {top_species} ({top_count})"
    )
