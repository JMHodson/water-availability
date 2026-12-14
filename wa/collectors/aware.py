"""County water stress from Argonne's AWARE-US characterization factors.

The factors ship with the repo as data/aware_us_cf.csv, converted from the Data sheet of
AWARE_US_CF.xlsx (https://greet.es.anl.gov/aware; Lee et al. 2019, Science of the Total
Environment 648:1313-1322). Argonne's site blocks automated downloads, so to update it,
download the xlsx by hand and rerun `python -m wa.collectors.aware path/to/AWARE_US_CF.xlsx`.

A value of -1 in the source marks a county with no factor; it is stored as NULL.
Each system is matched to a county by state + normalized county name (SDWIS lists the
first county served).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

from .. import db

SOURCE_ID = "aware_us"
CSV = Path(__file__).resolve().parents[2] / "data" / "aware_us_cf.csv"
MONTHS = [f"cf_{i:02d}" for i in range(1, 13)]


def county_key(name) -> str:
    s = str(name or "").lower().replace("&", "and")
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bste\.?\b", "ste", s)
    s = re.sub(r"\b(county|parish|borough|census area|city and borough|municipality)\b", " ", s)
    return re.sub(r"[^a-z0-9]", "", s)


def from_xlsx(path) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name="Data", header=None, skiprows=2, dtype={0: str}).iloc[:, :16]
    d.columns = ["fips", "state", "county", "cf_annual"] + MONTHS
    d = d[d["fips"].notna()].copy()
    d["fips"] = d["fips"].str.zfill(5)
    return d


def load(con, csv=CSV) -> dict:
    d = pd.read_csv(csv, dtype={"fips": str})
    vals = d[["cf_annual"] + MONTHS].where(d[["cf_annual"] + MONTHS] >= 0)
    d[["cf_annual"] + MONTHS] = vals
    d["cf_max"] = vals[MONTHS].max(axis=1)
    has = vals[MONTHS].notna().any(axis=1)
    d["cf_max_month"] = None
    d.loc[has, "cf_max_month"] = vals.loc[has, MONTHS].idxmax(axis=1).str[-2:].astype(int)
    con.execute("DELETE FROM county_stress")
    cols = ["fips", "state", "county", "county_key", "cf_annual", "cf_max", "cf_max_month"] + MONTHS + ["source_id"]
    d["county_key"] = d["county"].map(county_key)
    d["source_id"] = SOURCE_ID
    con.executemany(f"INSERT INTO county_stress({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(None if pd.isna(v) else v for v in row) for row in d[cols].itertuples(index=False)])
    # match systems
    keys = {(r[0], r[1]): r[2] for r in con.execute("SELECT state, county_key, fips FROM county_stress")}
    rows = con.execute("SELECT pwsid, state, county FROM systems").fetchall()
    matched, unmatched = 0, {}
    for pwsid, state, county in rows:
        first = re.split(r"[,;]", str(county or ""))[0].strip()
        fips = keys.get((state, county_key(first)))
        con.execute("UPDATE systems SET county_fips = ? WHERE pwsid = ?", (fips, pwsid))
        if fips:
            matched += 1
        elif county:
            unmatched[f"{state}:{first}"] = unmatched.get(f"{state}:{first}", 0) + 1
    con.commit()
    top = sorted(unmatched.items(), key=lambda x: -x[1])[:10]
    return {"counties": len(d), "systems_matched": matched, "systems": len(rows), "unmatched_top": top}


if __name__ == "__main__":  # convert a fresh download: python -m wa.collectors.aware AWARE_US_CF.xlsx
    from_xlsx(sys.argv[1]).to_csv(CSV, index=False)
    print("wrote", CSV)
