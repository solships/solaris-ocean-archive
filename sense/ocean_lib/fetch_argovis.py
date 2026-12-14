"""Fetch Argo float depth profiles from Argovis REST API."""

from .util import fetch_json, log
from datetime import datetime, timezone, timedelta
import urllib.parse


ARGOVIS_BASE = "https://argovis-api.colorado.edu"


def fetch_profiles(argovis_config):
    """Fetch recent Argo float profiles for a region.

    argovis_config: dict with 'bbox' [S, N, W, E] in degrees.
    Returns list of profile summaries, or None.
    """
    if not argovis_config:
        return None

    bbox = argovis_config.get("bbox")
    if not bbox or len(bbox) != 4:
        return None

    # Argovis wants a polygon as [[lon,lat],...] — build a box
    s, n, w, e = bbox
    polygon = [[w, s], [e, s], [e, n], [w, n], [w, s]]

    # Look back 30 days for recent profiles
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=30)

    params = {
        "startDate": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDate": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "polygon": str(polygon).replace(" ", ""),
        "data": "temperature,salinity",
    }

    url = f"{ARGOVIS_BASE}/argo?{urllib.parse.urlencode(params)}"

    log(f"  Fetching Argo profiles...")
    data = fetch_json(url, timeout=45)
    if data is None:
        return None

    if isinstance(data, dict) and "code" in data:
        log(f"  Argovis API error: {data.get('message', data.get('code'))}")
        return None

    if not isinstance(data, list):
        return None

    # Summarize: extract the most recent profiles (up to 5)
    profiles = []
    for entry in data[:5]:
        profile = _summarize_profile(entry)
        if profile:
            profiles.append(profile)

    log(f"  Found {len(data)} Argo profiles, summarized {len(profiles)}")
    return profiles if profiles else None


def _summarize_profile(entry):
    """Extract key data from an Argovis profile entry.

    Argovis data format:
      data_info: [[var_names], [info_keys], [[var1_info], [var2_info], ...]]
      data: [[temp_values_at_each_level], [sal_values], [pres_values]]

    Each sub-array in data corresponds to a variable in data_info[0],
    and each element within that sub-array corresponds to one depth level.
    """
    try:
        geo = entry.get("geolocation", {})
        coords = geo.get("coordinates", [None, None])

        # Get data arrays and variable names
        data_info = entry.get("data_info", [])
        data = entry.get("data", [])

        if not data_info or not data:
            return None

        # data_info[0] = list of variable names like ["temperature", "salinity", "pressure"]
        var_names = data_info[0] if isinstance(data_info[0], list) else []

        # Find indices into the data array for each variable
        temp_idx = _find_index(var_names, "temp")
        sal_idx = _find_index(var_names, "psal")
        pres_idx = _find_index(var_names, "pres")

        if temp_idx is None or pres_idx is None:
            return None
        if temp_idx >= len(data) or pres_idx >= len(data):
            return None

        # Extract the parallel arrays
        temps = data[temp_idx]
        pressures = data[pres_idx]
        sals = data[sal_idx] if sal_idx is not None and sal_idx < len(data) else []

        if not temps or not pressures:
            return None

        n_levels = len(temps)

        # Surface (shallowest = first element, typically ~5 dbar)
        surface_temp = temps[0]
        surface_sal = sals[0] if sals else None
        surface_pres = pressures[0]

        # Deep (deepest = last element)
        deep_temp = temps[-1] if n_levels > 1 else None
        deep_pres = pressures[-1] if n_levels > 1 else None

        # Find ~500 dbar reading (mid-depth)
        mid_temp = None
        for i, p in enumerate(pressures):
            if p is not None and 400 <= p <= 600:
                mid_temp = temps[i]
                break

        return {
            "id": entry.get("_id", "unknown"),
            "date": entry.get("timestamp", ""),
            "lat": coords[1] if len(coords) > 1 else None,
            "lon": coords[0],
            "surface_temp": round(surface_temp, 2) if surface_temp is not None else None,
            "surface_salinity": round(surface_sal, 2) if surface_sal is not None else None,
            "mid_temp_500m": round(mid_temp, 2) if mid_temp is not None else None,
            "deep_temp": round(deep_temp, 2) if deep_temp is not None else None,
            "max_depth_dbar": round(deep_pres, 0) if deep_pres is not None else None,
            "n_levels": n_levels,
        }
    except (KeyError, IndexError, TypeError) as e:
        log(f"  Argo profile parse error: {e}")
        return None


def _find_index(names, target):
    """Find index of a variable name (case-insensitive partial match)."""
    for i, name in enumerate(names):
        if isinstance(name, str) and target.lower() in name.lower():
            return i
    return None
