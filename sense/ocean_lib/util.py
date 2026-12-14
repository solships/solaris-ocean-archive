"""Shared utilities: HTTP fetch, logging, file I/O."""

import urllib.request
import urllib.error
import socket
import json
import os
from datetime import datetime, timezone


LOG_LINES = []


def log(msg):
    """Log a message to console and accumulate for file output."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {msg}"
    print(line)
    LOG_LINES.append(line)


def flush_log(path):
    """Write accumulated log lines to file."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            for line in LOG_LINES:
                f.write(line + "\n")
    except Exception:
        pass
    LOG_LINES.clear()


# Status codes returned by fetch_url_status, so callers can tell the
# difference between "this station is gone" and "the network blinked".
OK = "ok"
GONE = "gone"              # 404/410: the station does not exist. Never retry.
UNAVAILABLE = "unavailable"  # other HTTP error
TIMEOUT = "timeout"
ERROR = "error"

_RETRY_STATUSES = (UNAVAILABLE, TIMEOUT, ERROR)


def fetch_url_status(url, timeout=20, retries=2):
    """Fetch a URL, returning (text_or_None, status).

    Retries transient failures with a short backoff. A 404 is never retried:
    a station that does not exist will not start existing. Distinguishing the
    two matters because a silently-dropped station reads downstream as an
    ocean with nothing in it.
    """
    import time

    delay = 1.0
    last_status = ERROR
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "SOLARIS-Ocean-Translator/2.1"
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace"), OK
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None, GONE
            last_status = UNAVAILABLE
        except socket.timeout:
            last_status = TIMEOUT
        except Exception:
            last_status = ERROR

        if attempt < retries:
            time.sleep(delay)
            delay *= 3

    log(f"  FAIL [{last_status}] {url}")
    return None, last_status


def fetch_url(url, timeout=20, retries=2):
    """Fetch URL content, return string or None on failure."""
    text, _ = fetch_url_status(url, timeout=timeout, retries=retries)
    return text


def fetch_json(url, timeout=20):
    """Fetch URL and parse as JSON. Returns dict/list or None."""
    text = fetch_url(url, timeout=timeout)
    if text is None:
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError) as e:
        log(f"  JSON parse error for {url}: {e}")
        return None


def write_json(path, data):
    """Write data as JSON to path, creating dirs as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def write_text(path, text):
    """Write text to path, creating dirs as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def utc_now():
    """Current UTC datetime."""
    return datetime.now(timezone.utc)


def local_now():
    """Current local datetime."""
    return datetime.now()
