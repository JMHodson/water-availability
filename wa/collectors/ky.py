"""Kentucky: WRIS Portal per-system pages (Kentucky Infrastructure Authority).

Each drinking-water system page (https://wris.ky.gov/Portal/DwSysData/<PWSID>) has a
facility table: Facility Name | Design Capacity (MGD) | Ave. Daily Prod. (MGD) |
High Daily Prod. (MGD), plus a Totals row. Kentucky PWSIDs are already federal ids.

Stored: design_capacity per plant; max_day = the Totals row of High Daily Prod.
Caveat: that total adds each plant's own highest day, which can overstate the
system's coincident peak day for multi-plant systems.
Purchased water is reported only as annual volume, not contract capacity, so it
is not added to capacity (the headroom view flags purchasers instead).
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .. import db
from ..util import fetch, num

SOURCE_ID = "ky_wris"
URL = "https://wris.ky.gov/Portal/DwSysData/{id}"


def _rows(table):
    return [[" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]


def parse(html: str) -> dict:
    soup = BeautifulSoup(html or "", "lxml")
    out = {"plants": [], "total_design": None, "total_high": None, "total_avg": None, "modified": None}
    for t in soup.find_all("table"):
        if t.find("table"):
            continue
        rows = _rows(t)
        if not rows:
            continue
        head = " ".join(rows[0]).lower()
        if "design capacity" in head and "high daily" in head:
            for r in rows[1:]:
                if len(r) < 4:
                    continue
                name, design, avg, high = r[0], num(r[1]), num(r[2]), num(r[3])
                if name.lower().startswith("total"):
                    out["total_design"], out["total_avg"], out["total_high"] = design, avg, high
                elif name:
                    out["plants"].append({"name": name, "design_mgd": design, "avg_mgd": avg, "high_mgd": high})
    if out["plants"] and out["total_high"] is None:
        highs = [p["high_mgd"] for p in out["plants"] if p["high_mgd"] is not None]
        out["total_high"] = sum(highs) if highs else None
        avgs = [p["avg_mgd"] for p in out["plants"] if p["avg_mgd"] is not None]
        out["total_avg"] = sum(avgs) if avgs else None
    dates = re.findall(r"Date (?:System Management )?Last Modified:?\s*(\d{2})\.(\d{2})\.(\d{4})", soup.get_text(" "))
    if dates:
        out["modified"] = max(f"{y}-{m}-{d}" for m, d, y in dates)
    return out


def run(con, *, refresh=False, limit: int | None = None) -> dict:
    ids = [r["pwsid"] for r in con.execute(
        "SELECT pwsid FROM systems WHERE state='KY' AND pwsid LIKE 'KY%' ORDER BY population_served DESC")]
    if limit:
        ids = ids[:limit]
    db.clear_source(con, SOURCE_ID)
    stats = {"systems": len(ids), "with_plants": 0, "peak": 0, "plants": 0}
    for fed in ids:
        url = URL.format(id=fed)
        try:
            html = fetch(url, refresh=refresh)
        except Exception as e:  # keep going; one bad page should not stop the run
            stats.setdefault("errors", []).append(f"{fed}: {e}"[:120])
            continue
        rec = parse(html)
        if len(stats.setdefault("sample", [])) < 4:
            stats["sample"].append({"pwsid": fed, "plants": [(p["name"], p["design_mgd"], p["high_mgd"]) for p in rec["plants"]],
                                    "total_high": rec["total_high"], "modified": rec["modified"]})
        if not rec["plants"]:
            continue
        stats["with_plants"] += 1
        as_of = rec["modified"]
        common = dict(source_id=SOURCE_ID, pwsid=fed, state_id=fed, source_url=url)
        for p in rec["plants"]:
            if p["design_mgd"]:
                db.add_capacity(con, metric="design_capacity", value_mgd=p["design_mgd"],
                                facility=p["name"], as_of=as_of, **common)
                stats["plants"] += 1
        if rec["total_high"]:
            db.add_demand(con, metric="max_day", value_mgd=rec["total_high"], period=as_of, **common)
            stats["peak"] += 1
        if rec["total_avg"]:
            db.add_demand(con, metric="avg_day", value_mgd=rec["total_avg"], period=as_of, **common)
    con.commit()
    return stats
