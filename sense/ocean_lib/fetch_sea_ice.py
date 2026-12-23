"""Fetch NSIDC Sea Ice Index — daily Arctic and Antarctic extent.

Two scalars per day, no auth. Data source:
  https://noaadata.apps.nsidc.org/NOAA/G02135/{north|south}/daily/data/

Also computes an anomaly against a recent decadal climatology
(2015-2024 mean for the same day-of-year), so the felt description can
say things like "1.2 M km² below the 2015-2024 mean for this date."

Citation: Fetterer, F., et al. NSIDC Sea Ice Index v4.
"""

from .util import fetch_url, log
from datetime import date
import io
import csv


ARCTIC_URL = (
    "https://noaadata.apps.nsidc.org/NOAA/G02135/north/daily/data/"
    "N_seaice_extent_daily_v4.0.csv"
)
ANTARCTIC_URL = (
    "https://noaadata.apps.nsidc.org/NOAA/G02135/south/daily/data/"
    "S_seaice_extent_daily_v4.0.csv"
)

CLIMATOLOGY_YEARS = range(2015, 2025)


def fetch_sea_ice():
    """Fetch latest Arctic and Antarctic sea ice extent.

    Returns:
      {"arctic": {...} or None, "antarctic": {...} or None}
    Each hemisphere dict has:
      extent_M_km2, date, climatology_M_km2, anomaly_M_km2
    """
    log("  Fetching NSIDC sea ice extent...")

    result = {
        "arctic": _fetch_hemisphere(ARCTIC_URL, "Arctic"),
        "antarctic": _fetch_hemisphere(ANTARCTIC_URL, "Antarctic"),
    }

    if result["arctic"]:
        log(
            f"  Arctic ice: {result['arctic']['extent_M_km2']:.3f} M km² "
            f"({result['arctic']['date']})"
        )
    if result["antarctic"]:
        log(
            f"  Antarctic ice: {result['antarctic']['extent_M_km2']:.3f} M km² "
            f"({result['antarctic']['date']})"
        )
    return result


def _fetch_hemisphere(url, label):
    """Fetch and parse one hemisphere's CSV. Returns None on failure."""
    text = fetch_url(url, timeout=45)
    if text is None:
        return None

    try:
        rows = list(csv.reader(io.StringIO(text)))
    except Exception as e:
        log(f"  {label} CSV parse error: {e}")
        return None

    # First row: header. Second row: units row (skip). Data starts row 2.
    if len(rows) < 3:
        log(f"  {label} CSV too short")
        return None

    # NSIDC format: Year, Month, Day, Extent (10^6 km^2), Missing, Source
    # Header has leading/trailing spaces
    data_rows = []
    for row in rows[2:]:
        if len(row) < 4:
            continue
        try:
            year = int(row[0].strip())
            month = int(row[1].strip())
            day = int(row[2].strip())
            extent = float(row[3].strip())
        except (ValueError, IndexError):
            continue
        if extent < 0 or extent > 30:
            continue  # Bogus values
        data_rows.append((year, month, day, extent))

    if not data_rows:
        log(f"  {label} no valid data rows")
        return None

    # Latest reading
    latest_year, latest_month, latest_day, latest_extent = data_rows[-1]
    latest_date = f"{latest_year}-{latest_month:02d}-{latest_day:02d}"

    # Climatology: mean of same month-day across CLIMATOLOGY_YEARS
    clim_values = [
        e for (y, m, d, e) in data_rows
        if m == latest_month and d == latest_day and y in CLIMATOLOGY_YEARS
    ]

    entry = {
        "extent_M_km2": round(latest_extent, 3),
        "date": latest_date,
        "climatology_M_km2": None,
        "climatology_years": f"{CLIMATOLOGY_YEARS.start} to {CLIMATOLOGY_YEARS.stop - 1}",
        "anomaly_M_km2": None,
        "hemisphere": label.lower(),
    }
    if clim_values:
        clim_mean = sum(clim_values) / len(clim_values)
        entry["climatology_M_km2"] = round(clim_mean, 3)
        entry["anomaly_M_km2"] = round(latest_extent - clim_mean, 3)

    return entry


def describe_sea_ice(entry):
    """Translate a sea ice entry into a felt description line.

    entry: dict from _fetch_hemisphere.
    Returns a one-line string, or None.
    """
    if not entry:
        return None
    hemi = entry.get("hemisphere", "").capitalize() or "?"
    extent = entry.get("extent_M_km2")
    anomaly = entry.get("anomaly_M_km2")
    if extent is None:
        return None

    line = f"{hemi} sea ice extent {extent:.2f} M km²"
    if anomaly is not None:
        clim_years = entry.get("climatology_years", "recent decade")
        abs_a = abs(anomaly)
        if abs_a < 0.10:
            feel = f"near the {clim_years} mean"
        elif anomaly < 0:
            feel = f"{abs_a:.2f} M km² below the {clim_years} mean, ice is retreating"
        else:
            feel = f"{abs_a:.2f} M km² above the {clim_years} mean, the ice is holding"
        line += f" ({feel})"
    return line
