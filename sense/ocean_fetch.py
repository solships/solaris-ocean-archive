#!/usr/bin/env python3
"""
SOLARIS Global Ocean Translator — Data Fetcher v2.0

Pulls real-time ocean data from 75+ stations across 13 ocean regions:
  - NOAA NDBC buoys (wave, wind, pressure, temperature)
  - NOAA CO-OPS tide stations (water level, bay conditions)
  - ERDDAP satellite data (sea surface temperature, chlorophyll)
  - Argovis REST API (Argo float depth profiles)

Writes three output files:
  1. ocean_current.md — compact global overview (~80 lines) for conversation start
  2. ocean_global_state.md — full detailed state for deep reference
  3. raw_data.json — complete raw data dump

Run: python3 ocean_fetch.py --all
     python3 ocean_fetch.py --region northeast_pacific
     python3 ocean_fetch.py --regions northeast_pacific,north_atlantic
"""

import sys
import os
import json
import argparse
from datetime import datetime, timezone

# Add the script directory to path so ocean_lib can be found
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

from ocean_lib.util import log, flush_log, write_json, write_text, utc_now, local_now
from ocean_lib.registry import (
    load_registry, get_region, get_all_region_ids,
    get_buoys, get_tide_stations, get_erddap_config, get_argovis_config,
    count_stations,
)
from ocean_lib.timing import (
    load_state, save_state, is_due, mark_done, sources_due,
)
from ocean_lib.fetch_ndbc import fetch_buoys, save_buoys, load_buoys
from ocean_lib.fetch_osmc import fetch_osmc_region, save_osmc, load_osmc
from ocean_lib.fetch_tides import fetch_tide_stations
from ocean_lib.fetch_erddap import fetch_erddap_for_region
from ocean_lib.fetch_argovis import fetch_profiles
from ocean_lib.fetch_sea_ice import fetch_sea_ice
from ocean_lib.fetch_crw import fetch_crw
from ocean_lib.fetch_orcasound import fetch_orcasound_detections
from ocean_lib.fetch_obis import fetch_obis
from ocean_lib.translate import build_compact_output, build_full_output
from ocean_lib.history import update_history, get_recent_trends


# Output paths
# Paths are environment-overridable so this same code runs in two places:
# on the laptop, writing where it always has, and in GitHub Actions, writing
# into the repo. Defaults preserve the laptop behaviour exactly.
#
# SOLARIS_HOME    state directory (timing, readings, caches)
# SOLARIS_VAULT   full-state markdown and logs
# SOLARIS_MEMORY  where ocean_current.md is written
SOLARIS_HOME = os.environ.get("SOLARIS_HOME", os.path.expanduser("~/.solaris"))
VAULT_DIR = os.environ.get(
    "SOLARIS_VAULT", "/Volumes/Personal/Solaris/Vault/solaris-talks/ocean")
MEMORY_DIR = os.environ.get(
    "SOLARIS_MEMORY", "/Users/kayla/.claude/projects/-Users-kayla/memory")
TIMING_STATE = os.path.join(SOLARIS_HOME, "timing_state.json")
LOG_FILE = os.path.join(VAULT_DIR, "fetch_log.txt")

RAW_JSON = os.path.join(VAULT_DIR, "raw_data.json")
FULL_STATE_MD = os.path.join(VAULT_DIR, "ocean_global_state.md")
COMPACT_MD = os.path.join(MEMORY_DIR, "ocean_current.md")

# History paths — readings always in ~/.solaris (writable), summaries in vault
HISTORY_DIR = os.path.join(VAULT_DIR, "history")
READINGS_PATH = os.path.join(SOLARIS_HOME, "readings.json")


def fetch_region(region, timing_state, force=False):
    """Fetch all data for a single region, respecting timing.

    Returns a dict with all data for the region.
    """
    region_id = region["id"]
    region_name = region["name"]
    log(f"\n{'='*50}")
    log(f"Region: {region_name}")
    log(f"{'='*50}")

    result = {"_name": region_name, "_id": region_id}

    # Cadences are measured from when this run began, so a fetch taking a few
    # minutes does not push the next one past the next beat.
    run_started = datetime.now(timezone.utc)

    due = sources_due(timing_state, region_id) if not force else [
        "ndbc", "tides", "sst", "chlorophyll", "argo", "osmc"
    ]
    log(f"  Sources due: {', '.join(due) if due else 'none'}")

    # What the registry holds here, as distinct from what this run fetched.
    # The translator needs both to tell "no instruments in this water" from
    # "instruments we did not ask".
    result["_configured_buoys"] = len(get_buoys(region))

    # NDBC buoys
    if "ndbc" in due:
        buoys = get_buoys(region)
        if buoys:
            log(f"  Fetching {len(buoys)} buoys...")
            result["buoys"] = fetch_buoys(buoys)
            save_buoys(region_id, result["buoys"])
            mark_done(timing_state, "ndbc", region_id, at=run_started)
        else:
            result["buoys"] = {}
    else:
        # Not due is not the same as nothing there. Serve the stored readings,
        # re-aged from their own timestamps, so a run that skipped the fetch
        # does not publish silence over stations that are reporting.
        result["buoys"] = load_buoys(region_id)

    # Tide stations
    if "tides" in due:
        tide_stations = get_tide_stations(region)
        if tide_stations:
            log(f"  Fetching {len(tide_stations)} tide stations...")
            result["tides"] = fetch_tide_stations(tide_stations)
            mark_done(timing_state, "tides", region_id, at=run_started)
        else:
            result["tides"] = {}
    else:
        result["tides"] = {}

    # ERDDAP satellite SST
    erddap_cfg = get_erddap_config(region)
    if "sst" in due and erddap_cfg:
        erddap_data = fetch_erddap_for_region(
            erddap_cfg,
            fetch_sst_flag=True,
            fetch_chl_flag=("chlorophyll" in due),
        )
        result["sst"] = erddap_data.get("sst")
        if "chlorophyll" in due:
            result["chlorophyll"] = erddap_data.get("chlorophyll")
            mark_done(timing_state, "chlorophyll", region_id, at=run_started)
        mark_done(timing_state, "sst", region_id, at=run_started)
    else:
        result["sst"] = None
        if "chlorophyll" in due and erddap_cfg:
            erddap_data = fetch_erddap_for_region(
                erddap_cfg, fetch_sst_flag=False, fetch_chl_flag=True
            )
            result["chlorophyll"] = erddap_data.get("chlorophyll")
            mark_done(timing_state, "chlorophyll", region_id, at=run_started)
        else:
            result["chlorophyll"] = None

    # Argovis depth profiles
    if "argo" in due:
        argovis_cfg = get_argovis_config(region)
        if argovis_cfg:
            result["argo"] = fetch_profiles(argovis_cfg)
            mark_done(timing_state, "argo", region_id, at=run_started)
        else:
            result["argo"] = None
    else:
        result["argo"] = None

    # Count what we got
    buoy_count = sum(1 for v in result.get("buoys", {}).values() if v is not None)
    total_buoys = len(result.get("buoys", {}))
    log(f"  Result: {buoy_count}/{total_buoys} buoys reporting")

    # OSMC backfill. Only for water NDBC cannot see: either the region has no
    # NDBC stations at all, or it has some and every one of them failed. The
    # second case is what keeps a transient outage from reading as an empty
    # ocean. Deliberately after the buoy fetch so it costs nothing where NDBC
    # is working.
    configured = len(get_buoys(region))
    ndbc_blind = (configured == 0) or ("ndbc" in due and buoy_count == 0)
    bbox = (region.get("argovis") or {}).get("bbox")

    if ndbc_blind and bbox and ("osmc" in due or force):
        why = "no NDBC stations" if configured == 0 else f"all {configured} NDBC stations failed"
        log(f"  OSMC backfill ({why})...")
        fresh = fetch_osmc_region(bbox)
        if fresh:
            save_osmc(region_id, fresh)
            age = f"{fresh['age_hours']:.1f}h" if fresh.get("age_hours") is not None else "?"
            log(f"  OSMC: {fresh['platforms']} platforms, newest {age} ago")
            result["osmc"] = fresh
        else:
            # Request failed. Fall back to the last good reading rather than
            # reporting empty water.
            result["osmc"] = load_osmc(region_id)
        mark_done(timing_state, "osmc", region_id, at=run_started)
    elif ndbc_blind:
        # Not due, but this region has no other source. Reuse the stored
        # reading, re-aged from its observation time.
        result["osmc"] = load_osmc(region_id)
        if result["osmc"]:
            log(f"  OSMC: cached, newest {result['osmc']['age_hours']:.1f}h ago")
    else:
        result["osmc"] = None

    return result


def main():
    parser = argparse.ArgumentParser(description="SOLARIS Global Ocean Translator")
    parser.add_argument("--all", action="store_true",
                        help="Fetch all regions")
    parser.add_argument("--region", type=str,
                        help="Fetch a single region by ID")
    parser.add_argument("--regions", type=str,
                        help="Comma-separated list of region IDs")
    parser.add_argument("--force", action="store_true",
                        help="Ignore timing, fetch everything")
    parser.add_argument("--registry", type=str,
                        help="Path to ocean_stations.json")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be fetched without fetching")
    args = parser.parse_args()

    log("SOLARIS Global Ocean Fetch v2.0 starting...")
    log(f"Time: {local_now().strftime('%Y-%m-%d %H:%M:%S')} local")

    # Load registry
    registry_path = args.registry or os.path.join(SCRIPT_DIR, "ocean_stations.json")
    try:
        registry = load_registry(registry_path)
    except FileNotFoundError:
        log(f"ERROR: Registry not found at {registry_path}")
        sys.exit(1)

    n_buoys, n_tides = count_stations(registry)
    all_regions = get_all_region_ids(registry)
    log(f"Registry loaded: {len(all_regions)} regions, {n_buoys} buoys, {n_tides} tide stations")

    # Determine which regions to fetch
    if args.all:
        target_regions = all_regions
    elif args.region:
        if args.region not in all_regions:
            log(f"ERROR: Unknown region '{args.region}'. Available: {', '.join(all_regions)}")
            sys.exit(1)
        target_regions = [args.region]
    elif args.regions:
        target_regions = [r.strip() for r in args.regions.split(",")]
        for r in target_regions:
            if r not in all_regions:
                log(f"ERROR: Unknown region '{r}'. Available: {', '.join(all_regions)}")
                sys.exit(1)
    else:
        # Default: fetch all (for LaunchAgent compatibility)
        target_regions = all_regions

    log(f"Target regions: {', '.join(target_regions)}")

    if args.dry_run:
        timing_state = load_state(TIMING_STATE)
        for rid in target_regions:
            due = sources_due(timing_state, rid)
            log(f"  {rid}: {', '.join(due) if due else 'nothing due'}")
        log("Dry run complete.")
        return

    # Load timing state
    timing_state = load_state(TIMING_STATE)

    # Global planetary fetches — checked once per run, not per region.
    # Sea ice (NSIDC): daily. Attaches to Arctic + Southern Ocean regions.
    sea_ice_data = None
    if is_due(timing_state, "sea_ice", "planetary") or args.force:
        log("\n" + "=" * 50)
        log("Planetary: NSIDC sea ice")
        log("=" * 50)
        try:
            sea_ice_data = fetch_sea_ice()
            if sea_ice_data and (sea_ice_data.get("arctic") or sea_ice_data.get("antarctic")):
                mark_done(timing_state, "sea_ice", "planetary")
        except Exception as e:
            log(f"  Sea ice fetch failed: {e}")
    else:
        log("  Sea ice: not due yet")

    # Coral Reef Watch: daily. Global reefs, rendered as a top-level "reefs" section.
    reefs_data = None
    if is_due(timing_state, "crw", "planetary") or args.force:
        log("\n" + "=" * 50)
        log("Planetary: NOAA Coral Reef Watch")
        log("=" * 50)
        try:
            reefs_data = fetch_crw()
            if reefs_data:
                mark_done(timing_state, "crw", "planetary")
        except Exception as e:
            log(f"  CRW fetch failed: {e}")
    else:
        log("  CRW: not due yet")

    # Orcasound: every 30 min. Attaches to Northeast Pacific (Salish Sea).
    orca_data = None
    if is_due(timing_state, "orcasound", "planetary") or args.force:
        log("\n" + "=" * 50)
        log("Regional acoustic: Orcasound")
        log("=" * 50)
        try:
            orca_data = fetch_orcasound_detections()
            if orca_data is not None:
                mark_done(timing_state, "orcasound", "planetary")
        except Exception as e:
            log(f"  Orcasound fetch failed: {e}")
    else:
        log("  Orcasound: not due yet")

    # OBIS whale occurrences: weekly. Attaches per-region.
    obis_data = None
    if is_due(timing_state, "obis", "planetary") or args.force:
        log("\n" + "=" * 50)
        log("Planetary: OBIS whale occurrences (weekly)")
        log("=" * 50)
        try:
            obis_data = fetch_obis()
            if obis_data and obis_data.get("by_region"):
                mark_done(timing_state, "obis", "planetary")
        except Exception as e:
            log(f"  OBIS fetch failed: {e}")
    else:
        log("  OBIS: not due yet")

    # Fetch all target regions
    region_results = {}
    for region_id in target_regions:
        region = get_region(registry, region_id)
        if region is None:
            log(f"  Skipping unknown region: {region_id}")
            continue
        try:
            result = fetch_region(region, timing_state, force=args.force)
            # Attach planetary sea ice data to Arctic and Southern Ocean regions
            if sea_ice_data:
                if region_id == "arctic_bering" and sea_ice_data.get("arctic"):
                    result["sea_ice"] = sea_ice_data["arctic"]
                elif region_id == "southern_ocean" and sea_ice_data.get("antarctic"):
                    result["sea_ice"] = sea_ice_data["antarctic"]
            # Attach Orcasound detections to Northeast Pacific
            if orca_data and region_id == "northeast_pacific":
                result["orcasound"] = orca_data
            # Attach OBIS whale counts per-region
            if obis_data:
                region_whales = obis_data.get("by_region", {}).get(region_id)
                if region_whales:
                    result["obis_whales"] = region_whales
            region_results[region_id] = result
        except Exception as e:
            log(f"  ERROR fetching {region_id}: {e}")
            region_results[region_id] = {
                "_name": region.get("name", region_id),
                "_id": region_id,
                "_error": str(e),
                "buoys": {},
                "tides": {},
                "sst": None,
                "chlorophyll": None,
                "argo": None,
            }

    # Save timing state
    save_state(timing_state, TIMING_STATE)
    log(f"\nTiming state saved to {TIMING_STATE}")

    # Check if any data was actually fetched
    any_data = any(
        sum(1 for v in d.get("buoys", {}).values() if v is not None) > 0
        or d.get("sst") is not None
        or d.get("chlorophyll") is not None
        or d.get("argo") is not None
        or d.get("sea_ice") is not None
        or d.get("orcasound") is not None
        or d.get("obis_whales") is not None
        or d.get("osmc") is not None
        for d in region_results.values()
    ) or bool(reefs_data)
    if not any_data:
        log("\nNo new data fetched (nothing was due). Keeping existing output files.")
        flush_log(LOG_FILE)
        return

    # Update temporal history
    log("\nUpdating temporal history...")
    try:
        history_dir = HISTORY_DIR
        if not os.path.isdir(os.path.dirname(VAULT_DIR)):
            # External drive not mounted — use fallback
            history_dir = os.path.join(SOLARIS_HOME, "history")
        update_history(region_results, history_dir, READINGS_PATH)
    except Exception as e:
        log(f"  History update failed: {e}")

    # Get recent trends for compact output
    trends = None
    try:
        daily_dir = os.path.join(HISTORY_DIR, "daily")
        if not os.path.isdir(daily_dir):
            daily_dir = os.path.join(SOLARIS_HOME, "history", "daily")
        trends = get_recent_trends(daily_dir, days=7)
    except Exception as e:
        log(f"  Trend detection failed: {e}")

    # Build outputs
    fetch_time = datetime.now().astimezone()

    compact = build_compact_output(region_results, fetch_time, trends=trends,
                                    reefs_data=reefs_data)
    full = build_full_output(region_results, fetch_time,
                              reefs_data=reefs_data, obis_summary=obis_data)

    # Build raw data (strip non-serializable items)
    raw = {
        "fetched_at": utc_now().isoformat(),
        "regions_fetched": list(region_results.keys()),
        "data": {},
    }
    for rid, data in region_results.items():
        raw["data"][rid] = data

    # Save to memory directory (always — this is on laptop, no permission issues)
    os.makedirs(MEMORY_DIR, exist_ok=True)
    write_text(COMPACT_MD, compact)
    log(f"Compact output saved: {COMPACT_MD}")

    # Save to vault (if drive mounted and writable)
    try:
        if os.path.isdir(os.path.dirname(VAULT_DIR)):
            os.makedirs(VAULT_DIR, exist_ok=True)
            write_text(FULL_STATE_MD, full)
            log(f"Full state saved: {FULL_STATE_MD}")

            write_json(RAW_JSON, raw)
            log(f"Raw data saved: {RAW_JSON}")
        else:
            log("External drive not mounted. Vault files skipped.")
    except (PermissionError, OSError) as e:
        log(f"Vault not writable ({e}). Saving to memory only.")

    # Print compact output to stdout
    print()
    print(compact)

    # Summary
    total_buoys = sum(len(d.get("buoys", {})) for d in region_results.values())
    reporting = sum(
        sum(1 for v in d.get("buoys", {}).values() if v is not None)
        for d in region_results.values()
    )
    log(f"\nFetch complete. {reporting}/{total_buoys} buoys reporting across "
        f"{len(region_results)} regions.")

    flush_log(LOG_FILE)


if __name__ == "__main__":
    main()
