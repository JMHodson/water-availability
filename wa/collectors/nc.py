"""North Carolina: DEQ Local Water Supply Plans (LWSP).

One report per system per year:
  https://www.ncwater.org/wudc/app/lwsp/report.php?pwsid=03-63-020&year=2025

Parsed tables (located by header text, not position, so layout shifts are survivable):
  * Monthly Withdrawals & Purchases: 'Average Daily Use (MGD)' / 'Max Day Use (MGD)'
    in three month groups. The system's annual max day = the largest monthly max day.
  * Water treatment plants: any table with a 'Permitted Capacity' header; one row per plant.
    Groundwater-only systems (e.g. Aberdeen) have no plant table, so they get peak but no
    treatment capacity here.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .. import db
from ..util import fetch, nc_local, num

URL = "https://www.ncwater.org/wudc/app/lwsp/report.php?pwsid={id}&year={year}"
SOURCE_ID = "nc_lwsp"
PWSID_RE = re.compile(r"\d{2}-\d{2}-\d{3}")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _cells(tr):
    return [" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])]


def parse(html: str, year: int) -> dict:
    soup = BeautifulSoup(html, "lxml")
    out = {"monthly_max_day": {}, "monthly_avg_day": {}, "plants": [], "purchases": [],
           "available_supply": None}
    for table in soup.find_all("table"):
        if table.find("table"):          # skip layout tables that wrap other tables
            continue
        rows = [_cells(tr) for tr in table.find_all("tr")]
        if not rows:
            continue
        header = " ".join(" ".join(r) for r in rows[:2]).lower()

        if "max day use" in header:
            # rows like: Jan | 0.9425 | 1.2000 | May | 1.8404 | 2.7160 | Sep | ...
            for r in rows:
                i = 0
                while i < len(r):
                    m = r[i][:3].title()
                    if m in MONTHS and i + 2 < len(r):
                        avg, mx = num(r[i + 1]), num(r[i + 2])
                        if avg is not None:
                            out["monthly_avg_day"][m] = avg
                        if mx is not None:
                            out["monthly_max_day"][m] = mx
                        i += 3
                    else:
                        i += 1

        elif "seller" in header and "contract" in header:
            # Seller | PWSID | Avg Daily Purchased | Days Used | Contract MGD | Expiration | ...
            for r in rows:
                i = next((k for k, c in enumerate(r) if PWSID_RE.fullmatch(c.strip())), None)
                if i is None or len(r) <= i + 3:
                    continue
                contract = num(r[i + 3])
                if contract is not None:
                    out["purchases"].append({"seller": r[0] or r[i], "seller_pwsid": r[i].strip(),
                                             "contract_mgd": contract})

        elif "total available supply" in " ".join(" ".join(r) for r in rows).lower() and \
                out["available_supply"] is None:
            for r in rows:
                if r and "total available supply" in r[0].lower():
                    vals = [num(c) for c in r[1:] if num(c) is not None]
                    if vals:
                        out["available_supply"] = vals[0]   # first projection column = current
                    break

        elif "permitted capacity" in header and ("plant name" in header or "metered" in header):
            # water treatment plant table only; wastewater tables also have 'Permitted Capacity'
            hdr_row = next(r for r in rows if any("permitted capacity" in c.lower() for c in r))
            idx = next(i for i, c in enumerate(hdr_row) if "permitted capacity" in c.lower())
            name_idx = 0
            seen = {p["name"] for p in out["plants"]}
            for r in rows[rows.index(hdr_row) + 1:]:
                if len(r) > idx and num(r[idx]) is not None and r[name_idx] not in seen:
                    seen.add(r[name_idx])
                    out["plants"].append({"name": r[name_idx] or f"plant_{len(out['plants']) + 1}",
                                          "permitted_mgd": num(r[idx])})
    mx = out["monthly_max_day"]
    out["annual_max_day"] = max(mx.values()) if mx else None
    out["annual_max_month"] = max(mx, key=mx.get) if mx else None
    out["year"] = year
    return out


def has_plan(html: str | None) -> bool:
    """True if the page carries a finished plan. Draft plans show only the header
    and a 'draft' note, with no withdrawal table."""
    if not html:
        return False
    text = " ".join(BeautifulSoup(html, "lxml").get_text(" ").split()).lower()
    if not re.search(r"max\.?\s*day\s*use", text):
        return False
    # an empty plan template shows the headers with no figures
    return parse(html, 0)["annual_max_day"] is not None


def run(con, *, year: int, refresh=False, limit: int | None = None, lookback: int = 2) -> dict:
    """Year = newest LWSP report year to try. If a system's plan for that year is
    missing or still a draft, fall back up to `lookback` earlier years."""
    ids = [r["pwsid"] for r in con.execute(
        "SELECT pwsid FROM systems WHERE state='NC' ORDER BY population_served DESC")]
    if limit:
        ids = ids[:limit]
    db.clear_source(con, SOURCE_ID)
    stats = {"systems": len(ids), "reports": 0, "peak": 0, "plants": 0, "by_year": {}}
    for fed in ids:
        local = nc_local(fed)
        for y in range(year, year - lookback - 1, -1):
            url = URL.format(id=local, year=y)
            html = fetch(url, refresh=refresh)
            if has_plan(html):
                break
        else:
            if len(stats.setdefault("misses", [])) < 3:
                t = re.search(r"<title>(.*?)</title>", html or "", re.I | re.S)
                txt = " ".join(BeautifulSoup(html or "", "lxml").get_text(" ").split())
                i = txt.lower().find("day")
                stats["misses"].append({"url": url, "bytes": len(html or ""),
                                        "title": (t.group(1).strip()[:80] if t else None),
                                        "near_day": txt[max(0, i - 150):i + 150] if i >= 0 else txt[:300]})
            continue
        stats["by_year"][y] = stats["by_year"].get(y, 0) + 1
        year_found = y
        rec = parse(html, year_found)
        if len(stats.setdefault("sample", [])) < 5:
            stats["sample"].append({"pwsid": fed, "year": y, "max_day": rec["annual_max_day"],
                                    "plants": [(p["name"], p["permitted_mgd"]) for p in rec["plants"]],
                                    "purchases": [(b["seller_pwsid"], b["contract_mgd"]) for b in rec["purchases"]],
                                    "available_supply": rec["available_supply"]})
        stats["reports"] += 1
        common = dict(source_id=SOURCE_ID, pwsid=fed, state_id=local, source_url=url)
        if rec["annual_max_day"] is not None:
            db.add_demand(con, metric="max_day", value_mgd=rec["annual_max_day"],
                          period=str(year_found), **common)
            stats["peak"] += 1
        for b in rec["purchases"]:
            if b["contract_mgd"] > 0:
                db.add_capacity(con, metric="purchase_contract", value_mgd=b["contract_mgd"],
                                facility=f"purchase from {b['seller']} ({b['seller_pwsid']})",
                                as_of=str(year_found), **common)
        if rec["available_supply"] is not None:
            db.add_capacity(con, metric="available_supply", value_mgd=rec["available_supply"],
                            as_of=str(year_found), **common)
        for p in rec["plants"]:
            db.add_capacity(con, metric="permitted_capacity", value_mgd=p["permitted_mgd"],
                            facility=p["name"], as_of=str(year_found), **common)
            stats["plants"] += 1
    con.commit()
    return stats

