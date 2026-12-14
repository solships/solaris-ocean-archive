"""Station registry: load and query ocean_stations.json."""

import json
import os


def load_registry(path=None):
    """Load the station registry from JSON file.

    Returns the full registry dict with 'regions' key.
    """
    if path is None:
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "ocean_stations.json")
    # Also check next to the script itself
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "ocean_stations.json")
    with open(path) as f:
        return json.load(f)


def get_region(registry, region_id):
    """Get a single region dict by ID."""
    for region in registry["regions"]:
        if region["id"] == region_id:
            return region
    return None


def get_all_region_ids(registry):
    """Return list of all region IDs."""
    return [r["id"] for r in registry["regions"]]


def get_buoys(region):
    """Get NDBC buoy station entries from a region."""
    return region.get("buoys", [])


def get_tide_stations(region):
    """Get tide station entries from a region."""
    return region.get("tide_stations", [])


def get_erddap_config(region):
    """Get ERDDAP satellite data config for a region."""
    return region.get("erddap", {})


def get_argovis_config(region):
    """Get Argovis bounding box config for a region."""
    return region.get("argovis", {})


def count_stations(registry):
    """Count total buoys and tide stations across all regions."""
    buoys = 0
    tides = 0
    for region in registry["regions"]:
        buoys += len(region.get("buoys", []))
        tides += len(region.get("tide_stations", []))
    return buoys, tides
