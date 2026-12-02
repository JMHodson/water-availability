"""Shared helpers: polite cached HTTP, unit conversion, PWSID normalization."""

from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path

import requests

CACHE_DIR = Path(os.environ.get("WA_CACHE", ".cache"))
USER_AGENT = os.environ.get(
    "WA_USER_AGENT",
    "Water-Availability research crawler (contact: set WA_USER_AGENT to include an email)",
)
DELAY_S = float(os.environ.get("WA_DELAY", "1.0"))  # pause between live requests

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT
_last = 0.0


def fetch(url: str, *, refresh: bool = False, binary: bool = False, timeout: int = 60):
    """GET with an on-disk cache and a fixed delay between live requests.

    Returns text (or bytes if binary=True), or None on 404.
    """
    global _last
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = CACHE_DIR / hashlib.sha256(url.encode()).hexdigest()
    if key.exists() and not refresh:
        data = key.read_bytes()
        return data if binary else data.decode("utf-8", "replace")
    wait = DELAY_S - (time.monotonic() - _last)
    if wait > 0:
        time.sleep(wait)
    r = _session.get(url, timeout=timeout)
    _last = time.monotonic()
    if r.status_code == 404:
        return None
    r.raise_for_status()
    key.write_bytes(r.content)
    return r.content if binary else r.text


# --- units -------------------------------------------------------------------

_TO_MGD = {
    "mgd": 1.0,
    "gpd": 1e-6,
    "gpm": 1440 / 1e6,          # gallons per minute -> MGD
    "kgd": 1e-3,                # thousand gallons per day
    "afd": 0.325851,            # acre-feet per day
    "cfs": 0.646317,            # cubic feet per second
}


def to_mgd(value, unit: str) -> float:
    u = unit.strip().lower().replace(" ", "")
    if u not in _TO_MGD:
        raise ValueError(f"unknown flow unit: {unit!r}")
    return float(value) * _TO_MGD[u]


def num(text) -> float | None:
    """Parse '1,524.579 MGD' -> 1524.579; returns None for blanks/N/A."""
    if text is None:
        return None
    m = re.search(r"-?\d[\d,]*\.?\d*|-?\.\d+", str(text))
    return float(m.group(0).replace(",", "")) if m else None


# --- PWSIDs ------------------------------------------------------------------

def pwsid(state: str, local_id: str) -> str:
    """Build a federal PWSID ('NJ0906001') from a state's local form.

    Handles '0906001', '03-63-020', 'NJ0906001', 'CA1910067'.
    """
    state = state.upper()
    s = re.sub(r"[^0-9A-Za-z]", "", str(local_id)).upper()
    if s.startswith(state):
        s = s[len(state):]
    if not s.isdigit():
        raise ValueError(f"unexpected local id {local_id!r}")
    return f"{state}{s.zfill(7)}"


def nc_local(federal: str) -> str:
    """NC0363020 -> 03-63-020 (the form NC's LWSP site uses)."""
    d = federal[2:]
    return f"{d[0:2]}-{d[2:4]}-{d[4:7]}"
