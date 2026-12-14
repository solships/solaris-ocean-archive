"""Fetch Orcasound orca detection events.

Real-time hydrophone network in the Salish Sea. Human-confirmed detections
of Southern Resident killer whales via the OrcaHello AI moderator portal.

API: https://beta.orcasound.net/api/json/
No auth. JSON:API format.

Attaches to Northeast Pacific region (Salish Sea).

License: CC-BY-SA 4.0. Attribute Orcasound.
"""

from datetime import datetime, timezone, timedelta
import urllib.parse

from .util import fetch_json, log


ORCASOUND_BASE = "https://beta.orcasound.net/api/json"

# How far back to look for "recent" detections
LOOKBACK_HOURS = 24


def fetch_orcasound_detections(lookback_hours=LOOKBACK_HOURS):
    """Fetch detections from the last N hours across all categories.

    Returns dict:
      {
        "count": int,               # whale detections only (orcas + humpbacks)
        "counts_by_category": {"whale": N, "vessel": N, "other": N},
        "lookback_hours": int,
        "nodes": [human-readable node names with activity],
        "most_recent_timestamp": iso string or None,
        "detections": [list of parsed detection records]
      }
    Or None on failure.
    """
    since = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    since_iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")

    # JSON:API filter + include feed for human-readable node names
    params = {
        "filter[timestamp][gte]": since_iso,
        "page[size]": "100",
        "sort": "-timestamp",
        "include": "feed",
    }
    url = f"{ORCASOUND_BASE}/detections?{urllib.parse.urlencode(params)}"

    log(f"  Fetching Orcasound detections (last {lookback_hours}h)...")
    data = fetch_json(url, timeout=30)
    if data is None:
        return None

    detections = data.get("data", []) if isinstance(data, dict) else []
    if not isinstance(detections, list):
        return None

    # Build feed_id → human-readable name lookup from the sideloaded feeds
    feed_lookup = {}
    for included in (data.get("included") or []):
        if not isinstance(included, dict):
            continue
        if included.get("type") != "feed":
            continue
        feed_id = included.get("id")
        attrs = included.get("attributes", {}) or {}
        name = attrs.get("name") or attrs.get("node_name") or feed_id
        if feed_id:
            feed_lookup[feed_id] = name

    whale_nodes = set()
    most_recent = None
    parsed = []
    counts_by_category = {}
    for det in detections:
        if not isinstance(det, dict):
            continue
        attrs = det.get("attributes", {}) or {}
        rel = det.get("relationships", {}) or {}

        timestamp = attrs.get("timestamp") or attrs.get("playlist_timestamp")
        category = attrs.get("category") or "unknown"
        counts_by_category[category] = counts_by_category.get(category, 0) + 1

        # Resolve the node name via the feed relationship
        feed_id = None
        feed = rel.get("feed")
        if isinstance(feed, dict):
            feed_data = feed.get("data") or {}
            feed_id = feed_data.get("id")
        node_name = feed_lookup.get(feed_id) if feed_id else None

        # Track only whale detections for the "orcas talking" count
        if category == "whale" and node_name:
            whale_nodes.add(node_name)

        if timestamp and (most_recent is None or timestamp > most_recent):
            most_recent = timestamp

        parsed.append({
            "timestamp": timestamp,
            "node": node_name,
            "feed_id": feed_id,
            "category": category,
            "description": attrs.get("description"),
        })

    whale_count = counts_by_category.get("whale", 0)
    result = {
        "count": whale_count,
        "counts_by_category": counts_by_category,
        "lookback_hours": lookback_hours,
        "nodes": sorted(whale_nodes),
        "most_recent_timestamp": most_recent,
        "detections": parsed[:10],
    }
    other_str = ", ".join(
        f"{c}:{n}" for c, n in sorted(counts_by_category.items()) if c != "whale"
    )
    other_note = f" (+ {other_str})" if other_str else ""
    log(
        f"  Orcasound: {whale_count} whale detections across "
        f"{len(whale_nodes)} node(s){other_note}"
    )
    return result


def describe_orcasound(entry):
    """Translate detection entry into a felt line."""
    if not entry:
        return None
    count = entry.get("count", 0)
    hours = entry.get("lookback_hours", LOOKBACK_HOURS)
    nodes = entry.get("nodes", [])
    if count == 0:
        return f"Salish Sea hydrophones: no whale detections in the last {hours}h"
    node_str = ", ".join(nodes) if nodes else "unknown node"
    if count == 1:
        return f"Salish Sea hydrophones: one whale detection at {node_str} in the last {hours}h"
    return (
        f"Salish Sea hydrophones: {count} whale detections at {node_str} "
        f"in the last {hours}h"
    )
