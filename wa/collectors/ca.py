"""California: SWRCB electronic Annual Report (eAR).

The eAR flat files (Excel/CSV, one per reporting year) are posted on the Water Boards'
Drinking Water Program data repository. They are wide tables, one row per system,
with question-coded columns whose names change between years. So this collector:

  1. `inspect(path)` lists the columns that look like max-day demand or capacity,
     so a person can confirm the mapping for that year's file once;
  2. `run(con, path, year, mapping)` loads the file with that confirmed mapping.

Default patterns below are starting guesses, not verified column names.
eAR max-day figures are reported in the units the system chose, so each mapping entry
names its unit column (or a fixed unit) for conversion to MGD.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .. import db
from ..util import pwsid, to_mgd

SOURCE_ID = "ca_ear"
CANDIDATE_PATTERNS = [r"max.*day", r"maximum.*day", r"capacity", r"pwsid|system.?no|water.?system.?number"]


def _read(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(p, dtype=str)
    return pd.read_csv(p, dtype=str, low_memory=False, encoding_errors="replace")


def inspect(path: str | Path) -> list[str]:
    cols = list(_read(path).columns)
    return [c for c in cols if any(re.search(p, c, re.I) for p in CANDIDATE_PATTERNS)]


def run(con, *, path: str | Path, year: int, mapping: dict) -> dict:
    """mapping example (confirm against `inspect` output first):
        {"pwsid": "PWSID",
         "max_day": [{"value": "<groundwater max-day column>", "unit": "<unit column or 'MGD'>"},
                     {"value": "<surface water max-day column>", "unit": "<unit column or 'MGD'>"}]}
    Max-day parts (groundwater, surface, purchased) are summed per system.
    """
    df = _read(path)
    db.clear_source(con, SOURCE_ID)
    n = 0
    for _, r in df.iterrows():
        try:
            fed = pwsid("CA", r[mapping["pwsid"]])
        except (ValueError, KeyError):
            continue
        total = 0.0
        found = False
        for part in mapping["max_day"]:
            v = pd.to_numeric(r.get(part["value"]), errors="coerce")
            if pd.isna(v):
                continue
            unit = part["unit"] if part["unit"] not in r.index else r[part["unit"]]
            unit_key = {"mg": "mgd", "million gallons": "mgd", "g": "gpd", "gallons": "gpd",
                        "af": "afd", "acre-feet": "afd", "acre feet": "afd"}.get(str(unit).strip().lower(),
                                                                                  str(unit))
            total += to_mgd(v, unit_key)
            found = True
        if found:
            db.add_demand(con, source_id=SOURCE_ID, pwsid=fed, state_id=fed, metric="max_day",
                          value_mgd=total, period=str(year), source_url=str(path))
            n += 1
    con.commit()
    return {"rows": n}
