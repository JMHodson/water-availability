"""Vermont: ANR "Public Water Sources" open data (drawn from Vermont's SDWIS).

https://geodata.vermont.gov/datasets/VTANR::public-water-sources-1 (CSV download below).
One row per source (well, spring, intake) with PermittedYield, e.g. '400 GPM' or '0 GPD'.

Stored: source_capacity = sum of permitted yields of a community system's active primary
sources, only when every such source has a yield (otherwise the sum would understate
capacity). Large surface-water systems (Burlington, Champlain Water District, Rutland)
mostly have no yield listed. Vermont publishes no peak or production figures, so Vermont
systems get capacity and county stress but no headroom until a records request
(docs/requests/vermont.md) supplies max-day production.
"""
from __future__ import annotations

import io
import re

import pandas as pd

from .. import db
from ..util import fetch, to_mgd

SOURCE_ID = "vt_sources"
URL = "https://geodata.vermont.gov/api/download/v1/items/4c8db80cb2d04819b4d69053cf4609ae/csv?layers=161"


def parse_yield(s) -> float | None:
    m = re.match(r"\s*([\d.,]+)\s*(GPM|GPD|MGD)?", str(s or ""), re.I)
    if not m:
        return None
    unit = (m.group(2) or "GPM").lower()
    return to_mgd(float(m.group(1).replace(",", "")), unit)


def load(text: str) -> pd.DataFrame:
    d = pd.read_csv(io.StringIO(text), dtype=str, low_memory=False).apply(lambda s: s.str.strip())
    d = d[(d["SystemType"] == "C") & (d["SystemStatus"] == "A")
          & (d["FacilityStatus"] == "A") & (d["Availability"] == "P")].copy()
    d["yield_mgd"] = d["PermittedYield"].map(parse_yield)
    return d


def run(con, *, refresh=False) -> dict:
    d = load(fetch(URL, refresh=refresh))
    db.clear_source(con, SOURCE_ID)
    complete = partial = 0
    for wsid, g in d.groupby("WSID"):
        if g["yield_mgd"].isna().any() or not (g["yield_mgd"] > 0).any():
            partial += 1
            continue
        complete += 1
        for r in g.itertuples(index=False):
            db.add_capacity(con, source_id=SOURCE_ID, metric="source_capacity", value_mgd=r.yield_mgd,
                            pwsid=wsid, state_id=wsid, facility=f"{r.FacilityName} ({r.FacilityID})",
                            source_url=URL)
    con.commit()
    return {"community_systems": int(d["WSID"].nunique()), "with_complete_yields": complete,
            "missing_some_yields": partial}
