"""Fetch satellite data from ERDDAP: sea surface temperature and chlorophyll."""

from .util import fetch_json, fetch_url, log
from datetime import datetime, timezone, timedelta


# ERDDAP servers
COASTWATCH = "https://coastwatch.pfeg.noaa.gov/erddap"

# MUR SST dataset — 0.01° resolution, daily, global
SST_DATASET = "jplMURSST41"
# Aqua MODIS chlorophyll — Science Quality R2022, monthly composite, global 4km
CHL_DATASET = "erdMH1chlamday_R2022SQ"


def _erddap_point_url(server, dataset, variables, time_spec,
                      lat, lon, fmt="json"):
    """Build an ERDDAP griddap query URL for a single point.

    time_spec: 'last' or ISO date string
    lat, lon: point coordinates (must be in open ocean!)
    """
    var_parts = []
    for var in variables:
        var_parts.append(
            f"{var}[({time_spec})][({lat}):1:({lat})]"
            f"[({lon}):1:({lon})]"
        )
    constraint = ",".join(var_parts)
    return f"{server}/griddap/{dataset}.{fmt}?{constraint}"


def _get_sample_point(erddap_config):
    """Get a sample point for ERDDAP queries.

    Uses 'ocean_point' [lat, lon] if specified, otherwise bbox center.
    """
    pt = erddap_config.get("ocean_point")
    if pt and len(pt) == 2:
        return pt[0], pt[1]
    bbox = erddap_config.get("bbox")
    if bbox and len(bbox) == 4:
        return (bbox[0] + bbox[1]) / 2, (bbox[2] + bbox[3]) / 2
    return None, None


def fetch_sst(erddap_config):
    """Fetch sea surface temperature for a region.

    erddap_config: dict with 'ocean_point' [lat, lon] or 'bbox' [S,N,W,E].
    Returns dict with 'sst' (°C) and metadata, or None.
    """
    if not erddap_config:
        return None

    lat, lon = _get_sample_point(erddap_config)
    if lat is None:
        return None

    # Use 'last' time for most recent
    url = _erddap_point_url(
        COASTWATCH, SST_DATASET,
        ["analysed_sst"],
        "last",
        lat, lon
    )

    log(f"  Fetching SST from ERDDAP...")
    data = fetch_json(url, timeout=30)
    if data is None:
        return None

    try:
        table = data.get("table", {})
        rows = table.get("rows", [])
        col_names = table.get("columnNames", [])
        if rows and col_names:
            row = rows[0]
            result = {}
            for name, val in zip(col_names, row):
                result[name] = val
            # MUR SST is in Kelvin — convert to Celsius
            sst_key = "analysed_sst"
            if sst_key in result and result[sst_key] is not None:
                sst_val = float(result[sst_key])
                # MUR SST values > 100 are likely Kelvin
                if sst_val > 100:
                    sst_val -= 273.15
                result["sst_celsius"] = round(sst_val, 2)
            return result
    except (KeyError, IndexError, TypeError) as e:
        log(f"  SST parse error: {e}")
    return None


def fetch_chlorophyll(erddap_config):
    """Fetch chlorophyll-a concentration for a region.

    Returns dict with 'chlorophyll' (mg/m³) and metadata, or None.
    """
    if not erddap_config:
        return None

    lat, lon = _get_sample_point(erddap_config)
    if lat is None:
        return None

    url = _erddap_point_url(
        COASTWATCH, CHL_DATASET,
        ["chlor_a"],
        "last",
        lat, lon
    )

    log(f"  Fetching chlorophyll from ERDDAP...")
    data = fetch_json(url, timeout=30)
    if data is None:
        return None

    try:
        table = data.get("table", {})
        rows = table.get("rows", [])
        col_names = table.get("columnNames", [])
        if rows and col_names:
            row = rows[0]
            result = {}
            for name, val in zip(col_names, row):
                result[name] = val
            if "chlor_a" in result and result["chlor_a"] is not None:
                result["chlorophyll_mg_m3"] = round(float(result["chlor_a"]), 3)
            return result
    except (KeyError, IndexError, TypeError) as e:
        log(f"  Chlorophyll parse error: {e}")
    return None


def fetch_erddap_for_region(erddap_config, fetch_sst_flag=True,
                            fetch_chl_flag=True):
    """Fetch all ERDDAP data for a region.

    Returns dict with 'sst' and 'chlorophyll' sub-dicts.
    """
    result = {}
    if fetch_sst_flag:
        result["sst"] = fetch_sst(erddap_config)
    if fetch_chl_flag:
        result["chlorophyll"] = fetch_chlorophyll(erddap_config)
    return result
