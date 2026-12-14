"""Fetch NOAA CO-OPS tide, water temperature, and wind data."""

from .util import fetch_json, log


COOPS_BASE = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"


def _coops_url(station_id, product, datum=None):
    """Build a CO-OPS API URL."""
    params = (
        f"?date=latest&station={station_id}&product={product}"
        f"&units=metric&time_zone=lst_ldt&format=json"
    )
    if datum:
        params += f"&datum={datum}"
    return COOPS_BASE + params


def fetch_tide(station_id):
    """Fetch latest water level from a CO-OPS tide station.

    Returns dict with keys 'v' (water level), 't' (time), etc. or None.
    """
    url = _coops_url(station_id, "water_level", datum="MLLW")
    data = fetch_json(url)
    if data and "data" in data and len(data["data"]) > 0:
        return data["data"][-1]
    return None


def fetch_water_temp(station_id):
    """Fetch latest water temperature from a CO-OPS station."""
    url = _coops_url(station_id, "water_temperature")
    data = fetch_json(url)
    if data and "data" in data and len(data["data"]) > 0:
        return data["data"][-1]
    return None


def fetch_wind(station_id):
    """Fetch latest wind data from a CO-OPS station."""
    url = _coops_url(station_id, "wind")
    data = fetch_json(url)
    if data and "data" in data and len(data["data"]) > 0:
        return data["data"][-1]
    return None


def fetch_tide_station(station_entry):
    """Fetch all available data from a tide station entry.

    station_entry: dict with 'id', 'name', etc.
    Returns dict with tide, water_temp, wind data.
    """
    station_id = station_entry["id"]
    log(f"  Fetching tide station {station_id} ({station_entry.get('name', '')})...")

    result = {
        "_station": station_id,
        "_name": station_entry.get("name", station_id),
        "tide": fetch_tide(station_id),
        "water_temp": fetch_water_temp(station_id),
        "wind": fetch_wind(station_id),
    }
    return result


def fetch_tide_stations(station_list):
    """Fetch data for a list of tide station entries.

    Returns dict mapping station_id -> result dict.
    """
    results = {}
    for entry in station_list:
        results[entry["id"]] = fetch_tide_station(entry)
    return results
