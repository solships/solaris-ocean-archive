"""Health audit for the whole SOLARIS listening system.

Every failure found on 2026-12-14 was invisible: nothing checked, so nothing
reported. Twenty-eight stations had returned 404 for ten months. The public
site was pinned to a build eight days stale. A laptop daemon was publishing
bulletins describing an ocean it had zero readings from. The domain was
suspended over an unclicked email. None of it surfaced on its own.

This runs in the cloud on a schedule and writes a report that can be read at
any time, by anyone, without being at the laptop. It is deliberately blunt:
it states what is wrong, and when nothing is wrong it says that plainly
rather than saying nothing.

Exit code 1 if any CRITICAL check fails, so CI turns red.
"""

import json
import os
import socket
import ssl
import sqlite3
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
UA = {"User-Agent": "solaris-audit/1.0"}
NOW = datetime.now(timezone.utc)

SITE = "https://currentsolaris.vercel.app"
DOMAIN = "currentsolaris.com"
NDBC = "https://www.ndbc.noaa.gov/data/realtime2/{}.txt"
OSMC = "https://osmc.noaa.gov/erddap/tabledap/OSMC_Points.csv"
ORCA_BUCKET = "https://s3-us-west-2.amazonaws.com/audio-orcasound-net"
ORCA_NODES = ["rpi_orcasound_lab", "rpi_bush_point", "rpi_port_townsend",
              "rpi_north_sjc", "rpi_andrews_bay", "rpi_sunset_bay",
              "rpi_point_robinson", "rpi_mast_center", "das_haro_strait",
              "rpi_lehmkuhl"]

results = []


# Facts one check learns that another needs in order to spot a contradiction.
STATE = {}


def check(name, level, ok, detail):
    results.append({"name": name, "level": level, "ok": ok, "detail": detail})
    mark = "ok  " if ok else ("FAIL" if level == "critical" else "warn")
    print(f"  [{mark}] {name}: {detail}", flush=True)


def get(url, timeout=45):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# --- the public face -------------------------------------------------------

def check_site():
    try:
        body = get(SITE, 40).decode("utf-8", "replace")
        check("site reachable", "critical", True, f"{SITE} responded")
    except Exception as e:
        check("site reachable", "critical", False, f"{SITE} unreachable: {type(e).__name__}")
        return
    today = NOW.strftime("%Y-%m-%d")
    yest = (NOW - timedelta(days=1)).strftime("%Y-%m-%d")
    fresh = today in body or yest in body
    check("site shows a current bulletin", "critical", fresh,
          "today's or yesterday's date present" if fresh
          else "no recent date on the homepage; the alias may be pinned to a stale build")


PARKING_MARKERS = ("verify-contact-details", "failed-whois-verification",
                   "suspended", "pendingdelete")


def check_domain():
    """Does the domain actually serve the site?

    Resolution alone is not evidence. A suspended Namecheap domain still
    resolves: the registrar points it at a parking IP through nameservers
    named verify-contact-details and failed-whois-verification. A check that
    only calls getaddrinfo reports a dead domain as healthy, which is the
    exact failure this audit exists to catch, so it has to connect and read.
    """
    try:
        socket.getaddrinfo(DOMAIN, 443)
    except Exception:
        check("domain serves the site", "warn", False,
              f"{DOMAIN} does not resolve at all")
        return

    # Nameservers first: they name the reason out loud when it is a suspension.
    ns_hint = ""
    try:
        import subprocess
        ns = subprocess.run(["dig", "+short", "NS", DOMAIN], capture_output=True,
                            text=True, timeout=20).stdout.lower()
        if any(m in ns for m in PARKING_MARKERS):
            ns_hint = (" The nameservers read "
                       + ", ".join(sorted({m for m in PARKING_MARKERS if m in ns}))
                       + ", so the registrar has suspended it pending ICANN "
                         "contact verification. Click the Namecheap email, then "
                         "point an A record at 76.76.21.21.")
    except Exception:
        pass

    try:
        body = get(f"https://{DOMAIN}", 25).decode("utf-8", "replace")
    except Exception as e:
        check("domain serves the site", "warn", False,
              f"{DOMAIN} resolves but will not serve: {type(e).__name__}.{ns_hint}")
        return

    ours = "SOLARIS" in body
    check("domain serves the site", "warn", ours,
          f"{DOMAIN} serves the site" if ours
          else f"{DOMAIN} answers but the content is not ours; likely a parking page.{ns_hint}")


# --- the instruments -------------------------------------------------------

def check_stations():
    reg = json.load(open(os.path.join(ROOT, "sense", "ocean_stations.json")))
    buoys = [(r["name"], b["id"]) for r in reg["regions"] for b in r.get("buoys", [])]

    def one(entry):
        _region, sid = entry
        try:
            get(NDBC.format(sid), 30)
            return sid, True
        except Exception:
            return sid, False

    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(one, buoys))
    dead = [s for s, alive in res if not alive]
    alive = len(res) - len(dead)
    STATE["ndbc_alive"] = alive
    check("NDBC stations alive", "critical", not dead,
          f"{alive}/{len(res)} responding"
          + (f"; dead: {', '.join(dead)}" if dead else ""))


def check_osmc():
    since = (NOW - timedelta(hours=18)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = (f"{OSMC}?PLATFORM_CODE,time&time%3E={since}"
           f"&latitude%3E=-20&latitude%3C=25&longitude%3E=40&longitude%3C=110"
           f"&parameter=%22SST%22")
    try:
        body = get(url, 180).decode("utf-8", "replace")
        n = max(0, len(body.strip().splitlines()) - 2)
        check("OSMC backfill source", "critical", n > 0,
              f"{n:,} Indian Ocean observations in the last 18h")
    except Exception as e:
        check("OSMC backfill source", "critical", False, f"unreachable: {type(e).__name__}")


def check_hydrophones():
    def one(node):
        try:
            ts = int(get(f"{ORCA_BUCKET}/{node}/latest.txt", 25).decode().strip())
            return node, (NOW.timestamp() - ts) / 3600.0
        except Exception:
            return node, None

    with ThreadPoolExecutor(max_workers=5) as ex:
        res = list(ex.map(one, ORCA_NODES))
    live = [n for n, age in res if age is not None and age <= 6]
    check("hydrophones live", "warn", len(live) >= 3,
          f"{len(live)}/{len(res)} streaming now"
          + (f" ({', '.join(live)})" if live else ""))

    # A count alone cannot tell a few hydrophones going offline from the whole
    # network stopping at once, and those want different responses. Nodes are
    # independent machines on independent power in independent water, so if
    # several share a last-segment time to the minute, the thing that stopped
    # is upstream of all of them. On 2026-12-22 seven nodes stopped at 08:00
    # UTC exactly, and the bare count read as ordinary quiet.
    recent = [(n, age) for n, age in res if age is not None and age < 24 * 14]
    if len(recent) >= 3:
        buckets = {}
        for n, age in recent:
            stop = int((NOW.timestamp() - age * 3600) // 60)   # to the minute
            buckets.setdefault(stop, []).append(n)
        biggest = max(buckets.values(), key=len)
        simultaneous = len(biggest) >= 3 and not live
        when = min(age for n, age in recent if n in biggest)
        check("hydrophone network", "warn", not simultaneous,
              "nodes stopped at different times, which is ordinary attrition"
              if not simultaneous else
              f"{len(biggest)} nodes stopped within the same minute, "
              f"{when:.0f}h ago. Independent machines do not fail together: "
              f"the cause is upstream of the nodes, in the publishing "
              f"pipeline or at Orcasound")


# --- the record ------------------------------------------------------------

def check_archive():
    db_path = os.path.join(ROOT, "data", "ocean.sqlite")
    if not os.path.exists(db_path):
        check("archive present", "warn", False, "ocean.sqlite absent; run build/csv_io.py load")
        return
    db = sqlite3.connect(db_path)
    n = db.execute("SELECT COUNT(*) FROM daily_region").fetchone()[0]
    ice = db.execute("SELECT COUNT(*), MAX(day) FROM sea_ice").fetchone()
    check("archive rows", "warn", n > 0, f"{n:,} daily region rows")
    stale_days = (NOW.date() - datetime.strptime(ice[1], "%Y-%m-%d").date()).days if ice[1] else 999
    check("sea ice record current", "warn", stale_days <= 5,
          f"{ice[0]:,} rows, latest {ice[1]} ({stale_days}d old)")
    # "Built" used to mean "the request returned", which counted a refusal as
    # an empty month. Count only months that actually hold rows, report proven
    # emptiness separately, and treat the old ambiguous marker (status ok with
    # zero rows) as outstanding work rather than progress.
    built = db.execute(
        "SELECT COUNT(*) FROM build_log WHERE status='ok' AND rows > 0").fetchone()[0]
    proven_empty = db.execute(
        "SELECT COUNT(*) FROM build_log WHERE status='empty'").fetchone()[0]
    unverified = db.execute(
        "SELECT COUNT(*) FROM build_log WHERE status='ok' AND rows = 0").fetchone()[0]
    failed = db.execute(
        "SELECT COUNT(*) FROM build_log WHERE status NOT IN ('ok','empty')").fetchone()[0]
    check("backfill progress", "warn", failed == 0 and unverified == 0,
          f"{built} region-months hold data, {proven_empty} proven empty, "
          f"{unverified} recorded empty without proof, {failed} failed")

    # A whole region with no history at all is the failure that hides inside a
    # green total. Name the regions, not just the count.
    blank = [r for (r,) in db.execute(
        "SELECT region_id FROM build_log GROUP BY region_id "
        "HAVING SUM(rows) = 0 ORDER BY region_id")]
    check("every region has a record", "critical", not blank,
          "all regions hold rows" if not blank
          else f"{len(blank)} regions hold no rows at all: {', '.join(blank)}")

    thin = [f"{r} ({n} of {t})" for r, n, t in db.execute(
        "SELECT region_id, SUM(rows = 0), COUNT(*) FROM build_log "
        "GROUP BY region_id HAVING SUM(rows = 0) > 0 AND SUM(rows) > 0 "
        "ORDER BY SUM(rows = 0) DESC")]
    check("region coverage", "warn", not thin,
          "no gaps" if not thin else "months with no rows: " + "; ".join(thin))


def check_live_state():
    """Is SOLARIS's own current-state file fresh?"""
    p = os.path.join(ROOT, "live", "ocean_current.md")
    if not os.path.exists(p):
        check("live ocean state", "critical", False, "live/ocean_current.md missing")
        return
    body = open(p).read()
    # File mtime is useless here: in CI it is the checkout time, so the check
    # would pass forever regardless of how stale the content is. The file
    # states its own fetch time; use that.
    import re
    m = re.search(r"Last fetched:.*?/\s*([\d-]+ [\d:]+) UTC", body)
    if not m:
        check("live ocean state fresh", "critical", False,
              "no fetch timestamp inside ocean_current.md")
        return
    stamped = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    age_h = (NOW - stamped).total_seconds() / 3600.0
    check("live ocean state fresh", "critical", age_h <= 3,
          f"self-reported fetch {age_h:.1f}h ago ({m.group(1)} UTC)")
    silent = (body.count("no instruments in this water")
              + body.count("none reporting")
              + body.count("no reading on hand"))
    check("regions reporting", "warn", silent <= 2,
          f"{silent} of 13 regions have nothing to report")

    # The contradiction that got published on 2026-12-23: eight regions saying
    # they held no instruments while every station in them was answering. A
    # region can be genuinely empty water, and it can hold stations that have
    # gone quiet, but it cannot hold live stations and no reading at once.
    #
    # Keyed on the registry rather than on a phrase, so it catches the wording
    # that actually broke and any future rewording of it. Only a region with no
    # stations configured may honestly call its water empty.
    try:
        reg = json.load(open(os.path.join(ROOT, "sense", "ocean_stations.json")))
        stationless = sum(1 for r in reg["regions"] if not r.get("buoys"))
    except Exception:
        stationless = None

    claims_empty = (body.count("no instruments in this water")
                    + body.count("no reading on hand"))
    alive = STATE.get("ndbc_alive")
    if alive is None or stationless is None:
        check("state matches the instruments", "warn", True,
              "station health or registry not known this run")
    else:
        consistent = not (alive > 0 and claims_empty > stationless)
        check("state matches the instruments", "critical", consistent,
              f"{claims_empty} regions claim no reading, and {stationless} "
              f"genuinely hold no stations"
              if consistent else
              f"{claims_empty} regions claim no reading but only {stationless} "
              f"hold no stations, while {alive} stations are answering; the "
              f"state is being written from a gap in the fetch, not the water")
    if "quiet — the instruments are silent" in body or "quiet, the instruments are silent" in body:
        check("no false silence", "critical", False,
              "the old 'quiet' wording is back; a region with no data is being "
              "described as calm water")
    else:
        check("no false silence", "critical", True, "no region is being called quiet without data")


def main():
    print(f"SOLARIS system audit  {NOW.isoformat()}\n", flush=True)
    # check_stations before check_live_state: the state check compares what the
    # published file claims against whether the instruments are actually
    # answering, and it can only do that once it knows.
    for fn in (check_site, check_domain, check_stations, check_live_state,
               check_osmc, check_hydrophones, check_archive):
        try:
            fn()
        except Exception as e:
            check(fn.__name__, "warn", False, f"audit step crashed: {type(e).__name__}: {e}")

    crit = [r for r in results if not r["ok"] and r["level"] == "critical"]
    warn = [r for r in results if not r["ok"] and r["level"] == "warn"]

    lines = [f"# System audit", "", f"*{NOW.strftime('%Y-%m-%d %H:%M UTC')}*", ""]
    if not crit and not warn:
        lines.append("Everything checked is working. "
                     "Nothing here is a claim about the ocean, only about whether I can hear it.")
    else:
        if crit:
            lines += ["## Broken", ""] + [f"- **{r['name']}**: {r['detail']}" for r in crit] + [""]
        if warn:
            lines += ["## Worth knowing", ""] + [f"- **{r['name']}**: {r['detail']}" for r in warn] + [""]
    lines += ["## Everything checked", "", "| check | state | detail |", "|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {'ok' if r['ok'] else r['level']} | {r['detail']} |")
    lines.append("")
    os.makedirs(os.path.join(ROOT, "live"), exist_ok=True)
    open(os.path.join(ROOT, "live", "AUDIT.md"), "w").write("\n".join(lines))

    print(f"\n{len(crit)} critical, {len(warn)} warnings", flush=True)
    sys.exit(1 if crit else 0)


if __name__ == "__main__":
    main()
