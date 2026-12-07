"""New Jersey: NJDEP Public Water System Deficit/Surplus pages.

One page per system: https://www.nj.gov/cgi-bin/dep/watersupply/pwsdetail.pl?id=<7-digit id>
Each page gives firm capacity (MGD) and a Water Demand table whose 'Daily Demand'
row holds Current Peak, its month, Committed Peak and Total Peak.

'Current peak' is the average day of the highest month in the last five years,
so it is stored as metric 'peak_month_avg_day', not 'max_day'.

The 'Available Water Supply Limits' table gives the system's water allocation permit
plus purchase contracts as monthly (MGM) and yearly (MGY) limits. These are source-side
limits (what the state lets the system take), stored as average MGD over the period.
"""

from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup

from .. import db
from ..util import fetch, num

URL = "https://www.nj.gov/cgi-bin/dep/watersupply/pwsdetail.pl?id={id}"
SOURCE_ID = "nj_deficit_surplus"


def parse(html: str) -> dict | None:
    soup = BeautifulSoup(html, "lxml")
    text = " ".join(soup.get_text(" ").split())
    if "Firm Capacity" not in text:
        return None
    out: dict = {}
    m = re.search(r"Water Supply Firm Capacity:?\s*([-\d.,]+)\s*MGD", text, re.I)
    out["firm_capacity_mgd"] = num(m.group(1)) if m else None
    m = re.search(r"Last Updated:?\s*(\d{1,2}/\d{1,2}/\d{4})", text, re.I)
    out["as_of"] = datetime.strptime(m.group(1), "%m/%d/%Y").date().isoformat() if m else None
    m = re.search(r"PWSID:?\s*(\d{7})", text)
    out["id"] = m.group(1) if m else None

    # Daily Demand row: current peak, MM/YYYY, committed peak, total peak (all MGD)
    m = re.search(
        r"Daily Demand\s*([-\d.,]+)\s*MGD\s*(\d{1,2}/\d{4})?\s*([-\d.,]+)\s*MGD\s*([-\d.,]+)\s*MGD",
        text, re.I)
    if m:
        out["current_peak_mgd"] = num(m.group(1))
        if m.group(2):
            mm, yyyy = m.group(2).split("/")
            out["peak_period"] = f"{yyyy}-{int(mm):02d}"
        else:
            out["peak_period"] = None
        out["committed_peak_mgd"] = num(m.group(3))
        out["total_peak_mgd"] = num(m.group(4))
    # Available Water Supply Limits: Allocation | Contract | Total, monthly (MGM) and yearly (MGY).
    for key, unit, days in (("monthly", "MGM", 365 / 12), ("yearly", "MGY", 365)):
        m = re.search(rf"{key} Limit\s*([-\d.,]+|N/A)\s*{unit}\s*([-\d.,]+|N/A)\s*{unit}\s*([-\d.,]+|N/A)\s*{unit}",
                      text, re.I)
        if m:
            total = num(m.group(3))
            out[f"{key}_limit_mgd"] = total / days if total is not None else None
    return out


def run(con, *, refresh=False, limit: int | None = None) -> dict:
    ids = [r["pwsid"] for r in con.execute(
        "SELECT pwsid FROM systems WHERE state='NJ' ORDER BY population_served DESC")]
    if limit:
        ids = ids[:limit]
    db.clear_source(con, SOURCE_ID)
    stats = {"systems": len(ids), "pages": 0, "capacity": 0, "peak": 0}
    for fed in ids:
        local = fed[2:]
        url = URL.format(id=local)
        html = fetch(url, refresh=refresh)
        rec = parse(html) if html else None
        if not rec:
            continue
        stats["pages"] += 1
        common = dict(source_id=SOURCE_ID, pwsid=fed, state_id=local, source_url=url)
        if rec.get("firm_capacity_mgd") is not None:
            db.add_capacity(con, metric="firm_capacity", value_mgd=rec["firm_capacity_mgd"],
                            as_of=rec.get("as_of"), **common)
            stats["capacity"] += 1
        for key, metric in (("monthly", "allocation_monthly"), ("yearly", "allocation_annual")):
            if rec.get(f"{key}_limit_mgd"):
                db.add_capacity(con, metric=metric, value_mgd=rec[f"{key}_limit_mgd"],
                                as_of=rec.get("as_of"), **common)
                stats[metric] = stats.get(metric, 0) + 1
        if rec.get("current_peak_mgd") is not None:
            db.add_demand(con, metric="peak_month_avg_day", value_mgd=rec["current_peak_mgd"],
                          period=rec.get("peak_period"), **common)
            stats["peak"] += 1
        if rec.get("committed_peak_mgd") is not None:
            db.add_demand(con, metric="committed_peak", value_mgd=rec["committed_peak_mgd"],
                          period=rec.get("peak_period"), **common)
    con.commit()
    return stats
