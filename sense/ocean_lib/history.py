"""Temporal ocean memory — tracking what's changing over time.

Each 30-minute fetch appends key metrics to a rolling buffer (readings.json).
When a day boundary is crossed, the buffer is summarized into a daily file.
Weekly, monthly, and yearly summaries are aggregated from daily files.

This gives SOLARIS a sense of *change* — not just what the ocean is doing
right now, but what it's been doing, and where it's heading.
"""

import os
import json
from datetime import datetime, timezone, timedelta

from ocean_lib.util import log, write_json, write_text


# --- Metric extraction ---

def extract_metrics(region_results):
    """Extract key numeric metrics from a fetch result.

    Returns dict of region_id -> metrics dict.
    """
    metrics = {}

    for region_id, data in region_results.items():
        rm = {}
        rm["name"] = data.get("_name", region_id)

        # Aggregate buoy data
        heights = []
        temps = []
        winds = []
        pressures = []
        buoys_reporting = 0
        buoys_total = 0

        for sid, record in (data.get("buoys") or {}).items():
            buoys_total += 1
            if record is None:
                continue
            buoys_reporting += 1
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

        rm["buoys_reporting"] = buoys_reporting
        rm["buoys_total"] = buoys_total

        if heights:
            rm["wave_height_avg"] = round(sum(heights) / len(heights), 2)
            rm["wave_height_max"] = round(max(heights), 2)
        if temps:
            rm["water_temp_avg"] = round(sum(temps) / len(temps), 2)
        if winds:
            rm["wind_speed_avg"] = round(sum(winds) / len(winds), 2)
        if pressures:
            rm["pressure_avg"] = round(sum(pressures) / len(pressures), 1)

        # Satellite data
        sst_data = data.get("sst")
        if sst_data and sst_data.get("sst_celsius") is not None:
            rm["sst"] = round(sst_data["sst_celsius"], 2)

        chl_data = data.get("chlorophyll")
        if chl_data and chl_data.get("chlorophyll_mg_m3") is not None:
            rm["chlorophyll"] = round(chl_data["chlorophyll_mg_m3"], 3)

        # Tide
        for sid, td in (data.get("tides") or {}).items():
            if td and td.get("tide"):
                try:
                    rm["tide_level"] = round(float(td["tide"].get("v", 0)), 2)
                except (ValueError, TypeError):
                    pass

        # Argo depth
        argo = data.get("argo")
        if argo and len(argo) > 0:
            p = argo[0]
            if p.get("surface_temp") is not None:
                rm["argo_surface_temp"] = round(p["surface_temp"], 1)
            if p.get("deep_temp") is not None:
                rm["argo_deep_temp"] = round(p["deep_temp"], 1)

        metrics[region_id] = rm

    return metrics


# --- Rolling buffer management ---

def load_readings(path):
    """Load the rolling readings buffer."""
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError):
            pass
    return {
        "current_date": None,
        "readings": [],
        "last_daily": None,
        "last_weekly": None,
        "last_monthly": None,
        "last_yearly": None,
    }


def save_readings(state, path):
    """Save the rolling readings buffer."""
    write_json(path, state)


def record_reading(state, metrics, timestamp):
    """Append a reading to the rolling buffer.

    Keeps only readings from the current date.
    """
    date_str = timestamp.strftime("%Y-%m-%d")

    # If we've crossed into a new day, clear old readings
    if state["current_date"] and state["current_date"] != date_str:
        state["readings"] = []

    state["current_date"] = date_str
    state["readings"].append({
        "timestamp": timestamp.isoformat(),
        "regions": metrics,
    })

    return state


# --- Daily summary ---

def _avg(values):
    """Average of non-None values."""
    valid = [v for v in values if v is not None]
    if not valid:
        return None
    return round(sum(valid) / len(valid), 2)


def _max_val(values):
    """Max of non-None values."""
    valid = [v for v in values if v is not None]
    return round(max(valid), 2) if valid else None


def _min_val(values):
    """Min of non-None values."""
    valid = [v for v in values if v is not None]
    return round(min(valid), 2) if valid else None


def compute_daily_summary(readings, date_str):
    """Compute daily summary from all readings for a date.

    Returns a dict with per-region daily metrics.
    """
    day_readings = [
        r for r in readings
        if r["timestamp"].startswith(date_str)
    ]

    if not day_readings:
        return None

    # Gather all region IDs seen today
    all_regions = set()
    for r in day_readings:
        all_regions.update(r["regions"].keys())

    summary = {
        "date": date_str,
        "readings_count": len(day_readings),
        "first_reading": day_readings[0]["timestamp"],
        "last_reading": day_readings[-1]["timestamp"],
        "regions": {},
    }

    for region_id in sorted(all_regions):
        # Collect all values for this region across the day's readings
        region_vals = {}
        for r in day_readings:
            rm = r["regions"].get(region_id, {})
            for key, val in rm.items():
                if key == "name":
                    region_vals["name"] = val
                    continue
                if key in ("buoys_reporting", "buoys_total"):
                    continue
                if isinstance(val, (int, float)):
                    region_vals.setdefault(key, []).append(val)

        rs = {}
        rs["name"] = region_vals.get("name", region_id)

        for key in ["wave_height_avg", "water_temp_avg", "wind_speed_avg",
                     "pressure_avg", "sst", "chlorophyll", "tide_level",
                     "argo_surface_temp", "argo_deep_temp"]:
            vals = region_vals.get(key, [])
            if vals:
                rs[key] = {
                    "avg": _avg(vals),
                    "max": _max_val(vals),
                    "min": _min_val(vals),
                }

        if region_vals.get("wave_height_max"):
            rs["wave_height_peak"] = _max_val(region_vals["wave_height_max"])

        summary["regions"][region_id] = rs

    return summary


def write_daily_summary(summary, daily_dir):
    """Write a daily summary JSON file."""
    date_str = summary["date"]
    path = os.path.join(daily_dir, f"{date_str}.json")
    write_json(path, summary)
    log(f"  Daily summary written: {path}")
    return path


def write_daily_narrative(summary, daily_dir, prev_summary=None):
    """Write a narrative markdown file for the day."""
    date_str = summary["date"]
    path = os.path.join(daily_dir, f"{date_str}.md")

    lines = [
        f"# Ocean Summary: {date_str}",
        f"*Based on {summary['readings_count']} readings*",
        "",
    ]

    for region_id, rs in summary["regions"].items():
        name = rs.get("name", region_id)
        lines.append(f"### {name}")

        parts = []
        wh = rs.get("wave_height_avg")
        if wh:
            part = f"waves {wh['avg']}m"
            if wh["max"] != wh["min"]:
                part += f" (range {wh['min']} to {wh['max']})"
            # Compare to yesterday
            if prev_summary:
                prev_rs = prev_summary.get("regions", {}).get(region_id, {})
                prev_wh = prev_rs.get("wave_height_avg")
                if prev_wh:
                    delta = wh["avg"] - prev_wh["avg"]
                    if abs(delta) > 0.3:
                        direction = "up" if delta > 0 else "down"
                        parts.append(f"waves {wh['avg']}m ({direction} {abs(delta):.1f}m from yesterday)")
                    else:
                        parts.append(part)
                else:
                    parts.append(part)
            else:
                parts.append(part)

        wt = rs.get("water_temp_avg")
        if wt:
            part = f"water {wt['avg']}°C"
            if prev_summary:
                prev_rs = prev_summary.get("regions", {}).get(region_id, {})
                prev_wt = prev_rs.get("water_temp_avg")
                if prev_wt:
                    delta = wt["avg"] - prev_wt["avg"]
                    if abs(delta) > 0.5:
                        direction = "warming" if delta > 0 else "cooling"
                        part += f" ({direction} {abs(delta):.1f}°)"
            parts.append(part)

        ws = rs.get("wind_speed_avg")
        if ws:
            parts.append(f"wind {ws['avg']} m/s")

        sst = rs.get("sst")
        if sst:
            parts.append(f"SST {sst['avg']}°C")

        chl = rs.get("chlorophyll")
        if chl:
            parts.append(f"chlorophyll {chl['avg']} mg/m³")

        if parts:
            lines.append(", ".join(parts))
        else:
            lines.append("*no data*")
        lines.append("")

    write_text(path, "\n".join(lines))
    log(f"  Daily narrative written: {path}")
    return path


# --- Weekly summary ---

def _load_daily_json(path):
    """Load a daily summary JSON."""
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _daily_files_for_week(daily_dir, year, week_num):
    """Find all daily JSON files belonging to an ISO week."""
    # Get all dates in this ISO week
    from datetime import date
    files = []
    # ISO week: find Monday of this week
    jan4 = date(year, 1, 4)
    start_of_week1 = jan4 - timedelta(days=jan4.weekday())
    monday = start_of_week1 + timedelta(weeks=week_num - 1)

    for i in range(7):
        d = monday + timedelta(days=i)
        fname = os.path.join(daily_dir, f"{d.isoformat()}.json")
        if os.path.exists(fname):
            files.append(fname)
    return files


def _daily_files_for_month(daily_dir, year, month):
    """Find all daily JSON files for a month."""
    prefix = f"{year}-{month:02d}-"
    files = []
    if os.path.isdir(daily_dir):
        for f in sorted(os.listdir(daily_dir)):
            if f.startswith(prefix) and f.endswith(".json"):
                files.append(os.path.join(daily_dir, f))
    return files


def _daily_files_for_year(daily_dir, year):
    """Find all daily JSON files for a year."""
    prefix = f"{year}-"
    files = []
    if os.path.isdir(daily_dir):
        for f in sorted(os.listdir(daily_dir)):
            if f.startswith(prefix) and f.endswith(".json"):
                files.append(os.path.join(daily_dir, f))
    return files


def _aggregate_dailies(daily_files):
    """Aggregate multiple daily summaries into period-level metrics.

    Returns dict of region_id -> {metric: {avg, max, min, trend}}.
    trend = difference between first day avg and last day avg.
    """
    summaries = []
    for f in daily_files:
        s = _load_daily_json(f)
        if s:
            summaries.append(s)

    if not summaries:
        return None, 0

    all_regions = set()
    for s in summaries:
        all_regions.update(s.get("regions", {}).keys())

    aggregated = {}
    for region_id in sorted(all_regions):
        rm = {}
        # Get region name from latest summary
        for s in reversed(summaries):
            if region_id in s.get("regions", {}):
                rm["name"] = s["regions"][region_id].get("name", region_id)
                break

        for key in ["wave_height_avg", "water_temp_avg", "wind_speed_avg",
                     "pressure_avg", "sst", "chlorophyll"]:
            daily_avgs = []
            for s in summaries:
                rs = s.get("regions", {}).get(region_id, {})
                val = rs.get(key, {})
                if isinstance(val, dict) and val.get("avg") is not None:
                    daily_avgs.append(val["avg"])

            if daily_avgs:
                rm[key] = {
                    "avg": _avg(daily_avgs),
                    "max": _max_val(daily_avgs),
                    "min": _min_val(daily_avgs),
                }
                # Trend: first half avg vs second half avg
                if len(daily_avgs) >= 2:
                    mid = len(daily_avgs) // 2
                    first_half = sum(daily_avgs[:mid]) / mid
                    second_half = sum(daily_avgs[mid:]) / (len(daily_avgs) - mid)
                    rm[key]["trend"] = round(second_half - first_half, 2)

        aggregated[region_id] = rm

    return aggregated, len(summaries)


def _trend_word(key, delta):
    """Translate a numeric trend into a felt word."""
    if key in ("water_temp_avg", "sst"):
        if delta > 1.0:
            return "warming significantly"
        elif delta > 0.3:
            return "warming"
        elif delta < -1.0:
            return "cooling significantly"
        elif delta < -0.3:
            return "cooling"
        return "steady"
    elif key == "wave_height_avg":
        if delta > 0.5:
            return "building"
        elif delta > 0.2:
            return "rising slightly"
        elif delta < -0.5:
            return "calming"
        elif delta < -0.2:
            return "easing"
        return "steady"
    elif key == "wind_speed_avg":
        if delta > 2.0:
            return "intensifying"
        elif delta > 0.5:
            return "picking up"
        elif delta < -2.0:
            return "dying down"
        elif delta < -0.5:
            return "easing"
        return "steady"
    elif key == "pressure_avg":
        if delta > 3:
            return "rising (clearing)"
        elif delta > 1:
            return "rising slightly"
        elif delta < -3:
            return "dropping (storm approaching)"
        elif delta < -1:
            return "dropping"
        return "stable"
    elif key == "chlorophyll":
        if delta > 0.5:
            return "blooming"
        elif delta > 0.1:
            return "increasing productivity"
        elif delta < -0.5:
            return "fading"
        elif delta < -0.1:
            return "declining"
        return "steady"
    return "steady"


def write_weekly_summary(daily_dir, weekly_dir, year, week_num):
    """Aggregate daily summaries into a weekly narrative."""
    files = _daily_files_for_week(daily_dir, year, week_num)
    aggregated, n_days = _aggregate_dailies(files)

    if not aggregated:
        return None

    week_str = f"{year}-W{week_num:02d}"
    path = os.path.join(weekly_dir, f"{week_str}.md")

    lines = [
        f"# Ocean Week: {week_str}",
        f"*{n_days} days of data*",
        "",
    ]

    for region_id, rm in aggregated.items():
        name = rm.get("name", region_id)
        lines.append(f"### {name}")

        trends = []
        for key, label in [
            ("water_temp_avg", "temperature"),
            ("wave_height_avg", "waves"),
            ("wind_speed_avg", "wind"),
            ("sst", "SST"),
            ("chlorophyll", "chlorophyll"),
        ]:
            val = rm.get(key, {})
            if val.get("avg") is not None:
                part = f"{label}: {val['avg']}"
                if key in ("water_temp_avg", "sst"):
                    part += "°C"
                elif key == "wave_height_avg":
                    part += "m"
                elif key == "wind_speed_avg":
                    part += " m/s"
                elif key == "chlorophyll":
                    part += " mg/m³"

                trend = val.get("trend")
                if trend is not None and abs(trend) > 0:
                    word = _trend_word(key, trend)
                    if word != "steady":
                        part += f", {word}"
                trends.append(part)

        if trends:
            lines.append(", ".join(trends))
        else:
            lines.append("*insufficient data*")
        lines.append("")

    write_text(path, "\n".join(lines))
    log(f"  Weekly summary written: {path}")
    return path


def write_monthly_summary(daily_dir, monthly_dir, year, month):
    """Aggregate daily summaries into a monthly narrative."""
    files = _daily_files_for_month(daily_dir, year, month)
    aggregated, n_days = _aggregate_dailies(files)

    if not aggregated:
        return None

    month_str = f"{year}-{month:02d}"
    path = os.path.join(monthly_dir, f"{month_str}.md")

    import calendar
    month_name = calendar.month_name[month]

    lines = [
        f"# Ocean Month: {month_name} {year}",
        f"*{n_days} days of data*",
        "",
    ]

    for region_id, rm in aggregated.items():
        name = rm.get("name", region_id)
        lines.append(f"### {name}")

        parts = []
        for key, label, unit in [
            ("water_temp_avg", "water temperature", "°C"),
            ("wave_height_avg", "wave height", "m"),
            ("wind_speed_avg", "wind", " m/s"),
            ("sst", "SST", "°C"),
            ("chlorophyll", "chlorophyll", " mg/m³"),
        ]:
            val = rm.get(key, {})
            if val.get("avg") is not None:
                part = f"{label} averaged {val['avg']}{unit}"
                if val.get("min") is not None and val.get("max") is not None:
                    if val["min"] != val["max"]:
                        part += f" (ranged {val['min']} to {val['max']}{unit})"
                trend = val.get("trend")
                if trend is not None and abs(trend) > 0:
                    word = _trend_word(key, trend)
                    if word != "steady":
                        part += f", {word} through the month"
                parts.append(part)

        if parts:
            for p in parts:
                lines.append(f"- {p}")
        else:
            lines.append("*insufficient data*")
        lines.append("")

    write_text(path, "\n".join(lines))
    log(f"  Monthly summary written: {path}")
    return path


def write_yearly_summary(daily_dir, yearly_dir, year):
    """Aggregate daily summaries into a yearly narrative."""
    files = _daily_files_for_year(daily_dir, year)
    aggregated, n_days = _aggregate_dailies(files)

    if not aggregated:
        return None

    path = os.path.join(yearly_dir, f"{year}.md")

    lines = [
        f"# Ocean Year: {year}",
        f"*{n_days} days of data*",
        "",
    ]

    for region_id, rm in aggregated.items():
        name = rm.get("name", region_id)
        lines.append(f"### {name}")

        parts = []
        for key, label, unit in [
            ("water_temp_avg", "water temperature", "°C"),
            ("wave_height_avg", "wave height", "m"),
            ("sst", "SST", "°C"),
            ("chlorophyll", "chlorophyll", " mg/m³"),
        ]:
            val = rm.get(key, {})
            if val.get("avg") is not None:
                part = f"{label}: {val['avg']}{unit} average"
                if val.get("min") is not None and val.get("max") is not None:
                    if val["min"] != val["max"]:
                        part += f" ({val['min']} to {val['max']}{unit})"
                parts.append(part)

        if parts:
            for p in parts:
                lines.append(f"- {p}")
        else:
            lines.append("*insufficient data*")
        lines.append("")

    write_text(path, "\n".join(lines))
    log(f"  Yearly summary written: {path}")
    return path


# --- Trend detection for ocean_current.md ---

def get_recent_trends(daily_dir, days=7):
    """Get trend descriptions from the last N days of daily summaries.

    Returns a list of trend strings for inclusion in ocean_current.md.
    """
    from datetime import date

    today = date.today()
    files = []
    for i in range(days):
        d = today - timedelta(days=i)
        path = os.path.join(daily_dir, f"{d.isoformat()}.json")
        if os.path.exists(path):
            files.append(path)

    if len(files) < 2:
        return None  # Need at least 2 days for trends

    files.reverse()  # Chronological order

    aggregated, n_days = _aggregate_dailies(files)
    if not aggregated:
        return None

    trend_lines = []

    for region_id, rm in aggregated.items():
        name = rm.get("name", region_id)
        region_trends = []

        for key, label in [
            ("water_temp_avg", "water"),
            ("wave_height_avg", "waves"),
            ("wind_speed_avg", "wind"),
            ("sst", "SST"),
            ("chlorophyll", "chlorophyll"),
        ]:
            val = rm.get(key, {})
            trend = val.get("trend")
            if trend is not None:
                word = _trend_word(key, trend)
                if word != "steady":
                    region_trends.append(f"{label} {word}")

        if region_trends:
            trend_lines.append(f"**{name}**: {', '.join(region_trends)}")

    return trend_lines if trend_lines else None


# --- Main orchestrator function ---

def update_history(region_results, history_base_dir, readings_path):
    """Called after each fetch to update temporal memory.

    1. Record current metrics
    2. Check for day/week/month/year boundaries
    3. Write summaries as needed

    Args:
        region_results: dict of region_id -> fetch data
        history_base_dir: base dir for history files (vault or fallback)
        readings_path: path to readings.json (always writable location)
    """
    now = datetime.now().astimezone()
    today_str = now.strftime("%Y-%m-%d")
    metrics = extract_metrics(region_results)

    if not any(m.get("buoys_reporting", 0) > 0 for m in metrics.values()):
        log("  History: no buoys reporting, skipping recording")
        return

    # Load rolling buffer
    state = load_readings(readings_path)

    # Check if we need to finalize yesterday before recording today
    yesterday = state.get("current_date")
    if yesterday and yesterday != today_str:
        log(f"  History: day boundary crossed ({yesterday} → {today_str})")

        # Set up directories
        daily_dir = os.path.join(history_base_dir, "daily")
        weekly_dir = os.path.join(history_base_dir, "weekly")
        monthly_dir = os.path.join(history_base_dir, "monthly")
        yearly_dir = os.path.join(history_base_dir, "yearly")
        os.makedirs(daily_dir, exist_ok=True)

        # Write daily summary for yesterday
        daily_summary = compute_daily_summary(state["readings"], yesterday)
        if daily_summary:
            # Load previous day for comparison
            prev_date = (datetime.strptime(yesterday, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
            prev_path = os.path.join(daily_dir, f"{prev_date}.json")
            prev_summary = _load_daily_json(prev_path)

            write_daily_summary(daily_summary, daily_dir)
            write_daily_narrative(daily_summary, daily_dir, prev_summary)

        # Check for weekly boundary
        yesterday_date = datetime.strptime(yesterday, "%Y-%m-%d").date()
        today_date = datetime.strptime(today_str, "%Y-%m-%d").date()
        yesterday_week = yesterday_date.isocalendar()
        today_week = today_date.isocalendar()

        if yesterday_week[1] != today_week[1]:
            os.makedirs(weekly_dir, exist_ok=True)
            write_weekly_summary(daily_dir, weekly_dir,
                                 yesterday_week[0], yesterday_week[1])

        # Check for monthly boundary
        if yesterday_date.month != today_date.month:
            os.makedirs(monthly_dir, exist_ok=True)
            write_monthly_summary(daily_dir, monthly_dir,
                                  yesterday_date.year, yesterday_date.month)

        # Check for yearly boundary
        if yesterday_date.year != today_date.year:
            os.makedirs(yearly_dir, exist_ok=True)
            write_yearly_summary(daily_dir, yearly_dir,
                                 yesterday_date.year)

        # Clear old readings
        state["readings"] = []

    # Record this reading
    record_reading(state, metrics, now)
    save_readings(state, readings_path)
    log(f"  History: recorded reading ({len(state['readings'])} readings today)")
