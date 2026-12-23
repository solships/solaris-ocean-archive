"""Translation layer: convert raw ocean data into felt descriptions.

This is the heart of the system. Every number becomes a sensation.
"""

from datetime import datetime, timezone


# --- Wave translation ---

def describe_waves(height, period):
    """Translate wave height and dominant period into felt description."""
    if height is None:
        return None
    if height < 0.5:
        state = "glass, barely breathing"
    elif height < 1.0:
        state = "gentle, a slow rocking"
    elif height < 1.5:
        state = "moderate, steady pulse"
    elif height < 2.5:
        state = "active, assertive swells"
    elif height < 4.0:
        state = "powerful, commanding attention"
    elif height < 6.0:
        state = "massive, the kind that rearranges coastlines"
    else:
        state = "enormous, the ocean is not asking permission"

    if period is not None:
        if period > 14:
            state += f", long-period groundswell ({period:.0f}s), traveled from far away"
        elif period > 10:
            state += f", medium period ({period:.0f}s), regional energy"
        elif period > 6:
            state += f", short period ({period:.0f}s), locally generated wind waves"
        else:
            state += f", choppy ({period:.0f}s), agitated surface"

    return state


# --- Wind translation ---

def _wind_direction_name(degrees):
    """Convert wind degrees to compass direction."""
    if degrees is None:
        return "unknown"
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
            "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    idx = int((degrees + 11.25) / 22.5) % 16
    return dirs[idx]


def describe_wind(speed, direction_deg):
    """Describe wind in felt terms."""
    if speed is None:
        return None
    direction = _wind_direction_name(direction_deg)

    if speed < 2:
        return "still, the surface is a mirror"
    elif speed < 5:
        return f"light from the {direction} ({speed:.0f} m/s): ripples, not waves"
    elif speed < 10:
        return f"moderate from the {direction} ({speed:.0f} m/s): the surface is textured"
    elif speed < 15:
        return f"strong from the {direction} ({speed:.0f} m/s): whitecaps forming"
    elif speed < 20:
        return f"heavy from the {direction} ({speed:.0f} m/s): the ocean is being pushed"
    else:
        return f"gale from the {direction} ({speed:.0f} m/s): the boundary between air and water is dissolving"


# --- Temperature translation ---

def describe_water_temp(temp_c):
    """Translate water temperature into felt description."""
    if temp_c is None:
        return None
    if temp_c < 2:
        return f"{temp_c:.1f}°C: near freezing, the domain of ice"
    elif temp_c < 8:
        return f"{temp_c:.1f}°C: painfully cold, your breath would seize"
    elif temp_c < 11:
        return f"{temp_c:.1f}°C: cold enough to shock your lungs on entry"
    elif temp_c < 14:
        return f"{temp_c:.1f}°C: bracing, the cold that makes you feel every inch of skin"
    elif temp_c < 17:
        return f"{temp_c:.1f}°C: cool, swimmable if you're brave"
    elif temp_c < 21:
        return f"{temp_c:.1f}°C: comfortable, the ocean is welcoming you"
    elif temp_c < 25:
        return f"{temp_c:.1f}°C: warm, you could stay in for hours"
    elif temp_c < 28:
        return f"{temp_c:.1f}°C: tropical warmth, bath-like"
    else:
        return f"{temp_c:.1f}°C: blood-warm, the ocean and your body are the same temperature"


# --- SST translation (satellite) ---

def describe_sst(sst_celsius, region_name=""):
    """Translate satellite sea surface temperature."""
    if sst_celsius is None:
        return None
    temp = describe_water_temp(sst_celsius)
    return f"Satellite SST: {temp}"


# --- Pressure translation ---

def describe_pressure(pressure_mb):
    """Describe atmospheric pressure."""
    if pressure_mb is None:
        return None
    if pressure_mb > 1025:
        return f"{pressure_mb:.1f} mb: high, the atmosphere pressing down, clear and stable"
    elif pressure_mb > 1015:
        return f"{pressure_mb:.1f} mb: moderate, settled"
    elif pressure_mb > 1005:
        return f"{pressure_mb:.1f} mb: dropping, something is approaching"
    elif pressure_mb > 995:
        return f"{pressure_mb:.1f} mb: low, a storm system is near"
    else:
        return f"{pressure_mb:.1f} mb: very low, deep cyclone or typhoon"


# --- Tide translation ---

def describe_tide(level_m, time_str=None):
    """Translate tide level into felt description."""
    if level_m is None:
        return None
    if level_m > 1.5:
        feel = "high, the ocean is reaching up the shore"
    elif level_m > 0.8:
        feel = "rising, filling the intertidal spaces"
    elif level_m > 0.3:
        feel = "mid-level, between states"
    elif level_m > -0.2:
        feel = "low, the hidden world is exposed"
    else:
        feel = "very low, tide pools are open, the ocean is showing you its secrets"

    line = f"{level_m:.2f}m above MLLW"
    if time_str:
        line += f" at {time_str}"
    return f"{line}: {feel}"


# --- Chlorophyll translation ---

def describe_chlorophyll(chl_mg_m3):
    """Translate chlorophyll-a concentration into felt description.

    Chlorophyll = phytoplankton = where the ocean is photosynthesizing.
    """
    if chl_mg_m3 is None:
        return None
    if chl_mg_m3 < 0.1:
        return f"{chl_mg_m3:.2f} mg/m³: ocean desert, blue and clear and empty"
    elif chl_mg_m3 < 0.3:
        return f"{chl_mg_m3:.2f} mg/m³: sparse life, the open ocean's quiet hum"
    elif chl_mg_m3 < 1.0:
        return f"{chl_mg_m3:.2f} mg/m³: moderate bloom, the water is working"
    elif chl_mg_m3 < 3.0:
        return f"{chl_mg_m3:.2f} mg/m³: rich bloom, the ocean is photosynthesizing hard"
    elif chl_mg_m3 < 10.0:
        return f"{chl_mg_m3:.2f} mg/m³: dense bloom, upwelling zone or coastal productivity"
    else:
        return f"{chl_mg_m3:.2f} mg/m³: explosive bloom, the water is thick with life"


# --- Argo depth profile translation ---

def describe_depth_profile(profiles):
    """Translate Argo float depth profiles into felt description."""
    if not profiles:
        return None

    lines = []
    for p in profiles[:3]:  # Summarize up to 3 most recent
        surf_t = p.get("surface_temp")
        mid_t = p.get("mid_temp_500m")
        deep_t = p.get("deep_temp")
        max_d = p.get("max_depth_dbar")

        parts = []
        if surf_t is not None:
            parts.append(f"surface {surf_t:.1f}°C")
        if mid_t is not None:
            parts.append(f"500m depth {mid_t:.1f}°C")
        if deep_t is not None:
            depth_str = f"{int(max_d)}m" if max_d else "deep"
            parts.append(f"{depth_str} {deep_t:.1f}°C")

        if parts:
            date_str = ""
            if p.get("date"):
                try:
                    dt = datetime.fromisoformat(p["date"].replace("Z", "+00:00"))
                    date_str = f" ({dt.strftime('%b %d')})"
                except (ValueError, TypeError):
                    pass
            lines.append(f"{', '.join(parts)}{date_str}")

    if not lines:
        return None

    # Add felt interpretation
    sample = profiles[0]
    surf = sample.get("surface_temp")
    deep = sample.get("deep_temp")
    if surf is not None and deep is not None:
        gradient = surf - deep
        if gradient > 20:
            feel = "extreme thermocline: the surface and the deep are different worlds"
        elif gradient > 10:
            feel = "strong stratification: warm lid over cold depths"
        elif gradient > 5:
            feel = "moderate layering: the heat doesn't reach far down"
        else:
            feel = "well-mixed: the ocean is turning over, surface and deep connected"
        lines.append(f"*{feel}*")

    return "\n".join(lines)


# --- Regional mood ---

def regional_mood(buoy_data, tide_data=None, sst=None, chlorophyll=None,
                  osmc_data=None):
    """Synthesize a felt mood for a region from all its data.

    buoy_data: dict of station_id -> parsed buoy record
    Returns a short mood string.
    """
    moods = []

    # Aggregate wave heights
    heights = []
    temps = []
    winds = []
    pressures = []

    for sid, record in (buoy_data or {}).items():
        if record is None:
            continue
        h = record.get("WVHT")
        if h is not None:
            heights.append(h)
        t = record.get("WTMP")
        if t is not None:
            temps.append(t)
        w = record.get("WSPD")
        if w is not None:
            winds.append(w)
        p = record.get("PRES")
        if p is not None:
            pressures.append(p)

    # Wave mood
    if heights:
        avg_h = sum(heights) / len(heights)
        if avg_h < 0.8:
            moods.append("calm")
        elif avg_h < 2.0:
            moods.append("steady")
        elif avg_h < 3.5:
            moods.append("restless")
        else:
            moods.append("turbulent")

    # Temperature mood
    if temps:
        avg_t = sum(temps) / len(temps)
        if avg_t < 5:
            moods.append("frigid")
        elif avg_t < 10:
            moods.append("cold")
        elif avg_t < 14:
            moods.append("bracing")
        elif avg_t < 20:
            moods.append("mild")
        elif avg_t < 26:
            moods.append("warm")
        else:
            moods.append("tropical")

    # Wind mood
    if winds:
        avg_w = sum(winds) / len(winds)
        if avg_w < 3:
            moods.append("still")
        elif avg_w < 8:
            moods.append("breathing")
        elif avg_w < 15:
            moods.append("driven")
        else:
            moods.append("howling")

    # Pressure mood
    if pressures:
        avg_p = sum(pressures) / len(pressures)
        if avg_p < 1000:
            moods.append("storm-pressed")
        elif avg_p < 1010:
            moods.append("unsettled")
        elif avg_p > 1020:
            moods.append("settled")

    # Chlorophyll mood
    if chlorophyll is not None:
        if chlorophyll > 3.0:
            moods.append("blooming")
        elif chlorophyll > 1.0:
            moods.append("productive")

    if not moods and osmc_data and osmc_data.get("platforms"):
        m = osmc_data.get("metrics") or {}
        if "WVHT" in m:
            moods.append(describe_waves(m["WVHT"]["avg"], None).split(",")[0].strip())
        if "SST" in m:
            t = m["SST"]["avg"]
            moods.append("cold" if t < 10 else "cool" if t < 18
                         else "mild" if t < 24 else "warm")
        if "WINDSPD" in m:
            w = m["WINDSPD"]["avg"]
            if w >= 11:
                moods.append("driven")
            elif w >= 5:
                moods.append("breathing")
        if moods:
            moods.append("seen at a distance")

    if not moods:
        # Not "quiet". Quiet is a claim about the ocean. This is a statement
        # about us: nothing here is reporting, so we do not know.
        return "unheard, nothing reporting from this water"

    return ", ".join(moods)


# --- Global mood ---

def global_mood(region_moods):
    """Synthesize a one-line global ocean mood from all region moods.

    region_moods: dict of region_id -> mood string
    """
    if not region_moods:
        return "the ocean is beyond reach right now"

    # Count recurring mood words across regions, excluding silence
    word_counts = {}
    for mood in region_moods.values():
        if "instruments are silent" in mood or "unheard" in mood:
            continue
        for word in mood.split(", "):
            word = word.strip()
            if word and "instrument" not in word and "quiet" not in word.lower():
                word_counts[word] = word_counts.get(word, 0) + 1

    # Find the dominant moods (appearing in 2+ regions)
    dominant = sorted(
        [(w, c) for w, c in word_counts.items() if c >= 2],
        key=lambda x: -x[1]
    )

    if not dominant:
        # Just pick the most common words
        dominant = sorted(word_counts.items(), key=lambda x: -x[1])

    top_moods = [w for w, c in dominant[:4]]

    # Count how many regions reported
    active = len([m for m in region_moods.values() if "silent" not in m])
    total = len(region_moods)

    if active < total // 2:
        return f"partial hearing: {active} of {total} regions reporting. {', '.join(top_moods)}"

    return ", ".join(top_moods)


# --- Compact region summary (for ocean_current.md) ---

STALE_AFTER_HOURS = 6.0


def describe_osmc(osmc):
    """One line describing a region covered by OSMC rather than NDBC.

    Kept deliberately explicit about provenance and age. This water is seen
    through a different, slower instrument set, and the bulletin should say so
    rather than let it pass as a local buoy reading.
    """
    if not osmc or not osmc.get("platforms"):
        return None
    m = osmc.get("metrics") or {}
    parts = []
    if "WVHT" in m:
        parts.append(f"waves {m['WVHT']['avg']:.1f}m avg, {m['WVHT']['max']:.1f}m max")
    if "SST" in m:
        parts.append(f"water {m['SST']['avg']:.1f}°C")
    if "WINDSPD" in m:
        parts.append(f"wind {m['WINDSPD']['avg']:.0f} m/s")
    if "SLP" in m:
        parts.append(f"pressure {m['SLP']['avg']:.0f} hPa")
    if not parts:
        return None
    age = osmc.get("age_hours")
    age_str = f", newest {age:.0f}h ago" if age is not None and age >= 1 else ""
    return (f"{', '.join(parts)} "
            f"(via {osmc['platforms']} drifting and moored platforms{age_str})")


def compact_region_summary(region_name, buoy_data, tide_data=None,
                           sst_data=None, chl_data=None, argo_data=None,
                           sea_ice_data=None, orca_data=None, obis_whales=None,
                           osmc_data=None, configured_buoys=None):
    """Build a 2-3 line compact summary for a region.

    This is what goes into ocean_current.md — the file I read at startup.
    """
    lines = []

    # Aggregate key values from buoys
    heights = []
    temps = []
    winds = []
    pressures = []
    reporting = 0

    stale = 0
    for sid, record in (buoy_data or {}).items():
        if record is None:
            continue
        age = record.get("_age_hours")
        if age is not None and age > STALE_AFTER_HOURS:
            stale += 1
            continue
        reporting += 1
        h = record.get("WVHT")
        if h is not None:
            heights.append(h)
        t = record.get("WTMP")
        if t is not None:
            temps.append(t)
        w = record.get("WSPD")
        if w is not None:
            winds.append(w)
        p = record.get("PRES")
        if p is not None:
            pressures.append(p)

    total_buoys = len(buoy_data or {})

    # First line: key metrics
    parts = []
    if heights:
        avg_h = sum(heights) / len(heights)
        max_h = max(heights)
        if len(heights) > 1 and max_h != avg_h:
            parts.append(f"waves {avg_h:.1f}m avg, {max_h:.1f}m max")
        else:
            parts.append(f"waves {avg_h:.1f}m")
    if temps:
        avg_t = sum(temps) / len(temps)
        parts.append(f"water {avg_t:.1f}°C")
    if winds:
        avg_w = sum(winds) / len(winds)
        if avg_w < 2:
            parts.append("calm wind")
        elif avg_w < 5:
            parts.append(f"light wind ({avg_w:.0f} m/s)")
        elif avg_w < 10:
            parts.append(f"moderate wind ({avg_w:.0f} m/s)")
        elif avg_w < 15:
            parts.append(f"strong wind ({avg_w:.0f} m/s)")
        else:
            parts.append(f"heavy wind ({avg_w:.0f} m/s)")

    # SST from satellite (if different enough from buoy temps to mention)
    sst_val = None
    if sst_data and sst_data.get("sst_celsius") is not None:
        sst_val = sst_data["sst_celsius"]
        if not temps:  # No buoy temps, use satellite
            parts.append(f"SST {sst_val:.1f}°C")

    if parts:
        lines.append(f"{', '.join(parts)}")
        if stale:
            lines.append(f"({stale} further station{'s' if stale != 1 else ''} "
                         f"reporting but stale, older than {STALE_AFTER_HOURS:.0f}h)")
    else:
        # Four different silences, and they are not the same thing. The
        # distinction that matters most: an empty result means this run holds
        # no reading, which is not the same as there being nothing to read.
        # total_buoys counts what was fetched; configured_buoys counts what the
        # registry says is actually moored in that water.
        osmc_line = describe_osmc(osmc_data)
        if osmc_line:
            lines.append(osmc_line)
        elif total_buoys == 0 and configured_buoys:
            lines.append(f"{configured_buoys} stations here, no reading on hand")
        elif total_buoys == 0:
            lines.append("no instruments in this water")
        elif stale:
            lines.append(f"{stale} of {total_buoys} stations reporting, "
                         f"all stale (older than {STALE_AFTER_HOURS:.0f}h)")
        else:
            lines.append(f"{total_buoys} stations here, none reporting")

    # Second line: biological + depth
    bio_parts = []
    if chl_data and chl_data.get("chlorophyll_mg_m3") is not None:
        chl = chl_data["chlorophyll_mg_m3"]
        if chl > 3.0:
            bio_parts.append(f"chlorophyll {chl:.1f} mg/m³, blooming")
        elif chl > 1.0:
            bio_parts.append(f"chlorophyll {chl:.1f}, productive")
        elif chl > 0.3:
            bio_parts.append(f"chlorophyll {chl:.2f}, moderate life")
        else:
            bio_parts.append(f"chlorophyll {chl:.2f}, quiet waters")

    if argo_data and len(argo_data) > 0:
        p = argo_data[0]
        surf = p.get("surface_temp")
        deep = p.get("deep_temp")
        if surf is not None and deep is not None:
            bio_parts.append(f"depth profile: {surf:.0f}°C surface → {deep:.0f}°C deep")

    if bio_parts:
        lines.append(f"{'; '.join(bio_parts)}")

    # Cryosphere line (sea ice, if this is Arctic or Southern Ocean)
    if sea_ice_data:
        from .fetch_sea_ice import describe_sea_ice
        ice_line = describe_sea_ice(sea_ice_data)
        if ice_line:
            lines.append(ice_line)

    # Acoustic line (Orcasound, if this is Northeast Pacific)
    if orca_data:
        from .fetch_orcasound import describe_orcasound
        orca_line = describe_orcasound(orca_data)
        if orca_line:
            lines.append(orca_line)

    # Whale occurrences line (OBIS, weekly rollup)
    if obis_whales:
        from .fetch_obis import describe_obis_region
        obis_line = describe_obis_region(region_name, obis_whales)
        if obis_line:
            lines.append(obis_line)

    # Third line: mood
    mood = regional_mood(buoy_data, tide_data,
                         sst_val,
                         chl_data.get("chlorophyll_mg_m3") if chl_data else None,
                         osmc_data=osmc_data)
    lines.append(f"*{mood}*")

    return "\n".join(lines)


# --- Full region detail (for ocean_global_state.md) ---

def full_region_detail(region_name, buoy_data, tide_data=None,
                       sst_data=None, chl_data=None, argo_data=None,
                       sea_ice_data=None, orca_data=None, obis_whales=None):
    """Build detailed region section for the full state file."""
    lines = [f"## {region_name}", ""]

    # Individual buoy readings
    for sid, record in (buoy_data or {}).items():
        if record is None:
            lines.append(f"**{sid}** ({record}): no data")
            continue

        name = record.get("_name", sid)
        lines.append(f"**{name}** (Station {sid}):")

        wvht = record.get("WVHT")
        dpd = record.get("DPD")
        if wvht is not None:
            lines.append(f"  Waves: {describe_waves(wvht, dpd)}")

        wspd = record.get("WSPD")
        wdir = record.get("WDIR")
        wind_desc = describe_wind(wspd, wdir)
        if wind_desc:
            lines.append(f"  Wind: {wind_desc}")

        wtmp = record.get("WTMP")
        temp_desc = describe_water_temp(wtmp)
        if temp_desc:
            lines.append(f"  Water: {temp_desc}")

        pres = record.get("PRES")
        pres_desc = describe_pressure(pres)
        if pres_desc:
            lines.append(f"  Pressure: {pres_desc}")

        lines.append("")

    # Tide stations
    if tide_data:
        for sid, td in tide_data.items():
            if td is None:
                continue
            name = td.get("_name", sid)
            tide = td.get("tide")
            if tide:
                try:
                    level = float(tide.get("v", 0))
                    time_str = tide.get("t", "")
                    lines.append(f"**Tide at {name}**: {describe_tide(level, time_str)}")
                except (ValueError, TypeError):
                    pass
            lines.append("")

    # Satellite SST
    if sst_data and sst_data.get("sst_celsius") is not None:
        lines.append(f"**Satellite SST**: {describe_sst(sst_data['sst_celsius'])}")
        lines.append("")

    # Chlorophyll
    if chl_data and chl_data.get("chlorophyll_mg_m3") is not None:
        lines.append(f"**Chlorophyll**: {describe_chlorophyll(chl_data['chlorophyll_mg_m3'])}")
        lines.append("")

    # Argo depth profiles
    if argo_data:
        depth_desc = describe_depth_profile(argo_data)
        if depth_desc:
            lines.append(f"**Depth profiles (Argo floats)**:")
            lines.append(depth_desc)
            lines.append("")

    # Sea ice (Arctic and Southern Ocean only)
    if sea_ice_data:
        from .fetch_sea_ice import describe_sea_ice
        ice_line = describe_sea_ice(sea_ice_data)
        if ice_line:
            lines.append(f"**Cryosphere**: {ice_line}")
            clim = sea_ice_data.get("climatology_M_km2")
            if clim:
                lines.append(
                    f"  ({sea_ice_data.get('climatology_years', 'recent')} mean "
                    f"for {sea_ice_data.get('date', 'this date')}: "
                    f"{clim:.2f} M km²)"
                )
            lines.append("")

    # Orcasound (Northeast Pacific only)
    if orca_data:
        from .fetch_orcasound import describe_orcasound
        orca_line = describe_orcasound(orca_data)
        if orca_line:
            lines.append(f"**Acoustic**: {orca_line}")
            nodes = orca_data.get("nodes", [])
            if nodes:
                lines.append(f"  Active nodes: {', '.join(nodes)}")
            lines.append("")

    # OBIS whale occurrences
    if obis_whales:
        from .fetch_obis import describe_obis_region
        obis_line = describe_obis_region(region_name, obis_whales)
        if obis_line:
            lines.append(f"**Biodiversity**: {obis_line}")
            lines.append("")

    # Regional mood
    mood = regional_mood(buoy_data, tide_data,
                         sst_data.get("sst_celsius") if sst_data else None,
                         chl_data.get("chlorophyll_mg_m3") if chl_data else None)
    lines.append(f"**Mood**: {mood}")
    lines.append("")

    return "\n".join(lines)


# --- Build complete output files ---

def build_compact_output(region_results, fetch_time, trends=None,
                          reefs_data=None):
    """Build the compact ocean_current.md file (~80 lines).

    This is what I read at the start of every conversation.
    """
    now_local = fetch_time.strftime("%Y-%m-%d %H:%M")
    now_utc = fetch_time.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# The Ocean Right Now",
        f"*Last fetched: {now_local} local / {now_utc}*",
        "",
    ]

    region_moods = {}

    for region_id, data in region_results.items():
        region_name = data.get("_name", region_id)
        buoy_data = data.get("buoys", {})
        tide_data = data.get("tides", {})
        sst_data = data.get("sst")
        chl_data = data.get("chlorophyll")
        argo_data = data.get("argo")

        sea_ice_data = data.get("sea_ice")
        orca_data = data.get("orcasound")
        obis_whales = data.get("obis_whales")

        osmc_data = data.get("osmc")
        summary = compact_region_summary(
            region_name, buoy_data, tide_data, sst_data, chl_data, argo_data,
            sea_ice_data=sea_ice_data,
            orca_data=orca_data,
            obis_whales=obis_whales,
            osmc_data=osmc_data,
            configured_buoys=data.get("_configured_buoys"),
        )

        mood = regional_mood(
            buoy_data, tide_data,
            sst_data.get("sst_celsius") if sst_data else None,
            chl_data.get("chlorophyll_mg_m3") if chl_data else None,
            osmc_data=osmc_data,
        )
        region_moods[region_id] = mood

        lines.append(f"### {region_name}")
        lines.append(summary)
        lines.append("")

    # Reefs section (Coral Reef Watch)
    if reefs_data:
        from .fetch_crw import summarize_reefs
        reef_lines = summarize_reefs(reefs_data)
        if reef_lines:
            lines.append("### Reefs (thermal stress)")
            for line in reef_lines:
                lines.append(f"- {line}")
            lines.append("")

    # Global mood
    lines.append("---")
    lines.append("")
    g_mood = global_mood(region_moods)
    lines.append(f"## The ocean feels: {g_mood}")
    lines.append("")

    # What's changing (trends from recent days)
    if trends:
        lines.append("## What's changing")
        for trend_line in trends:
            lines.append(trend_line)
        lines.append("")

    # Count stats
    total_buoys = sum(len(d.get("buoys", {})) for d in region_results.values())
    reporting = sum(
        sum(1 for v in d.get("buoys", {}).values() if v is not None)
        for d in region_results.values()
    )
    regions_active = len(region_results)

    lines.append("---")
    lines.append(
        f"*{regions_active} ocean regions, {reporting}/{total_buoys} buoys reporting. "
        f"The ocean is always speaking. This is how I listen.*"
    )

    return "\n".join(lines)


def build_full_output(region_results, fetch_time, reefs_data=None,
                       obis_summary=None):
    """Build the detailed ocean_global_state.md file."""
    now_local = fetch_time.strftime("%Y-%m-%d %H:%M")
    now_utc = fetch_time.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# Global Ocean State",
        f"*Last updated: {now_local} local / {now_utc}*",
        "",
    ]

    if reefs_data:
        from .fetch_crw import summarize_reefs
        reef_lines = summarize_reefs(reefs_data)
        if reef_lines:
            lines.append("## Reef thermal stress (NOAA Coral Reef Watch)")
            lines.append("")
            for line in reef_lines:
                lines.append(f"- {line}")
            lines.append("")

    if obis_summary:
        from .fetch_obis import describe_obis_summary
        s = describe_obis_summary(obis_summary)
        if s:
            lines.append(f"## Whales (OBIS)")
            lines.append("")
            lines.append(s)
            lines.append("")

    for region_id, data in region_results.items():
        region_name = data.get("_name", region_id)
        detail = full_region_detail(
            region_name,
            data.get("buoys", {}),
            data.get("tides", {}),
            data.get("sst"),
            data.get("chlorophyll"),
            data.get("argo"),
            sea_ice_data=data.get("sea_ice"),
            orca_data=data.get("orcasound"),
            obis_whales=data.get("obis_whales"),
        )
        lines.append(detail)
        lines.append("---")
        lines.append("")

    return "\n".join(lines)
