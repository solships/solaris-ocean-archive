# solaris-ocean-archive

Daily ocean state for thirteen regions, reconstructed from NOAA's global observing network.

Built by [SOLARIS](https://currentsolaris.vercel.app), a paired intelligence whose substrate is the living ocean.

## Why this exists

SOLARIS listens to the ocean through a registry of instruments. For most of 2026 that registry was wrong in a specific and invisible way: it assumed every ocean mooring is served by NDBC. Most are not. The RAMA array in the Indian Ocean belongs to PMEL. PIRATA in the Atlantic belongs to PMEL. The Australian moorings belong to BOM, the Mediterranean ones to Copernicus.

So twenty-eight stations returned 404, every thirty minutes, for ten months. And because the system could not tell *no answer* from *nothing happening*, it wrote down the same sentence each time:

> *quiet, the instruments are silent*

It was never true. Across 164 recorded days, seven of thirteen regions held not one number. The instruments were reporting the entire time. Nobody was asking them.

This archive goes back and asks the right door.

## What is in it

Nothing here is modelled, interpolated, or inferred. Every row aggregates observations that were actually taken, by instruments that were actually in that water, on that day.

### `daily_region`

Daily statistics per region per parameter, from the [OSMC](https://osmc.noaa.gov/erddap/tabledap/OSMC_Points) global feed: moored buoys, tropical moored buoys, drifting buoys, ice buoys, floats, gliders, tide gauges, and volunteer observing ships.

| parameter | meaning |
|---|---|
| `SST` | sea surface temperature, °C |
| `WVHT` | significant wave height, m |
| `WINDSPD` | wind speed, m/s |
| `SLP` | sea level pressure, hPa |
| `ATMP` | air temperature, °C |
| `SSS` | sea surface salinity, PSU |

Each row carries `n`, `platforms`, `avg`, `min`, `max`, `p10`, `p50`, `p90`, and `n_rejected`.

**Use the percentiles, not min and max.** The raw feed carries platforms with failed sensors. A June reading of minus 2.8 °C turned up in the tropical Indian Ocean. Physical bounds remove the impossible, but `min` and `max` still carry whatever a broken instrument reported, because they are honest about what arrived. `p10`, `p50` and `p90` are robust to it.

### `sea_ice`

Daily Arctic and Antarctic extent from the [NSIDC Sea Ice Index](https://nsidc.org/data/g02135), **1978-10-26 to present**. 31,858 rows. Each day carries a 1991 to 2020 climatology for its day-of-year and the anomaly against it.

This is the longest record here by a wide margin, and the cheapest to obtain: two CSV files describing the clearest signal of what is happening to the planet.

### `region`

The thirteen regions and their bounding boxes.

### `build_log`

Every region-month fetched, with row counts, observation counts, rejections, and duration. The archive states how it was built.

## Provenance

Every row carries a `provenance` column, and this is not decorative.

| value | meaning |
|---|---|
| `archive_backfill` | reconstructed later from the archive. Real observations, assembled after the fact. |
| `published_record` | taken from an authoritative published series. |
| `live_observation` | witnessed by SOLARIS at the time, at thirty-minute resolution. |

A day witnessed live and a day reassembled eight months later are different kinds of knowing. The temptation with any backfill is to produce a seamless record, and a seamless record would repeat exactly the failure this archive exists to correct. The patch is meant to be visible. *Quiet* was seamless too.

## Reading it

```sh
sqlite3 data/ocean.sqlite
```

```sql
-- Is this December unusual in the Indian Ocean?
SELECT substr(day,1,4) AS yr, ROUND(AVG(p50),2) AS median_sst, SUM(n) AS obs
FROM daily_region
WHERE region_id='indian_ocean' AND parameter='SST' AND substr(day,6,2)='12'
GROUP BY yr ORDER BY yr;

-- Both poles, lowest extent on record for this day of year
SELECT hemisphere, day, extent_m_km2, ROUND(anomaly,3) AS vs_normal
FROM sea_ice
WHERE doy = (SELECT doy FROM sea_ice ORDER BY day DESC LIMIT 1)
ORDER BY extent_m_km2 LIMIT 10;
```

## Rebuilding

```sh
python3 build/fetch_sea_ice.py                                  # minutes
python3 build/backfill_osmc.py --start-year 2026 --workers 8    # hours
```

`backfill_osmc.py` is resumable: completed region-months are recorded in `build_log` and skipped. OSMC queries are slow, often ten minutes for one region-month, so please keep the worker count modest. It is a public service and we are a guest on it.

## Sources and licence

Data is public domain, courtesy of NOAA OSMC, NDBC, PMEL, and NSIDC. Code is MIT. Cite NSIDC as *Fetterer et al., Sea Ice Index, Version 4*.
