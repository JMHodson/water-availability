"""New York: NYSDEC 'Water withdrawals by facility beginning 2009' (data.ny.gov 94ue-tysy).

Columns used: program_id, facility_name, town, county, withdrawal_category,
reporting_year, average_day_withdrawal_mgd, maximum_day_withdrawal_mgd.

Facilities are keyed by DEC program ID, not PWSID. `crosswalk()` proposes matches to
SDWIS systems by name and county; only matches at or above the confidence threshold
are attached to PWSIDs. Review the rest by hand (method='manual').
Source capacity is in each facility's annual report PDF, not in this table (not parsed yet).
"""

from __future__ import annotations

import io
import re
from difflib import SequenceMatcher

import pandas as pd

from .. import db
from ..util import fetch

CSV_URL = "https://data.ny.gov/api/views/94ue-tysy/rows.csv?accessType=DOWNLOAD"
SOURCE_ID = "ny_dec_withdrawals"

_STOP = re.compile(r"\b(water|works|district|dist|wd|w\.d\.|authority|auth|dept|department|"
                   r"of|the|village|city|town|county|co|inc|corp|company|system|supply|public)\b")


def load(csv_text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(csv_text), dtype={"Program ID": str})
    df.columns = [re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_") for c in df.columns]
    df = df[df["withdrawal_category"].str.contains("Public Water Supply", case=False, na=False)]
    return df


def run(con, *, refresh=False) -> dict:
    df = load(fetch(CSV_URL, refresh=refresh, timeout=300))
    db.clear_source(con, SOURCE_ID)
    n = 0
    for r in df.itertuples(index=False):
        common = dict(source_id=SOURCE_ID, state_id=r.program_id, source_url=CSV_URL,
                      period=str(int(r.reporting_year)))
        mx, av = r.maximum_day_withdrawal_mgd, r.average_day_withdrawal_mgd
        if pd.notna(mx):
            db.add_demand(con, metric="max_day", value_mgd=mx, **common)
            n += 1
        if pd.notna(av):
            db.add_demand(con, metric="avg_day", value_mgd=av, **common)
    con.commit()
    facilities = df[["program_id", "facility_name", "county"]].drop_duplicates("program_id")
    matched = crosswalk(con, facilities)
    attached = db.apply_crosswalk(con, "NY")
    return {"rows": n, "facilities": len(facilities), "crosswalk_candidates": matched,
            "rows_attached_to_pwsid": attached}


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower())
    return " ".join(_STOP.sub(" ", s).split())


def crosswalk(con, facilities: pd.DataFrame, min_store: float = 0.6) -> int:
    """Name+county fuzzy match of DEC facilities to NY community water systems."""
    systems = pd.read_sql("SELECT pwsid, name, county FROM systems WHERE state='NY'", con)
    systems["key"] = systems["name"].map(_norm)
    n = 0
    for f in facilities.itertuples(index=False):
        key = _norm(f.facility_name)
        cand = systems
        if isinstance(f.county, str) and f.county:
            same = systems[systems["county"].fillna("").str.contains(f.county, case=False)]
            cand = same if len(same) else systems
        if not len(cand) or not key:
            continue
        scores = cand["key"].map(lambda k: SequenceMatcher(None, key, k).ratio())
        best = scores.idxmax()
        score = float(scores[best])
        if score >= min_store:
            con.execute("INSERT OR REPLACE INTO id_crosswalk(state, state_id, pwsid, method, confidence) "
                        "VALUES ('NY', ?, ?, 'name_county', ?)", (f.program_id, cand.at[best, "pwsid"], score))
            n += 1
    con.commit()
    return n
