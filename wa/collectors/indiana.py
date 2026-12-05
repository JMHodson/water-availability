"""Indiana: DNR Significant Water Withdrawal Facility (SWWF) data.

One statewide zip (https://www.in.gov/dnr/static/water/swwf/IN-SWWF.zip) holds
  Fac.xls  one row per well/intake: County (1-92, alphabetical), RegNo, MWU Code,
           Facility, Source Code, Source ID, Capacity (GPM)
  WU.xls   monthly withdrawals per source, Units TG (thousand gallons)
Public supply rows have MWU Code 'PS'. Facilities are not keyed by PWSID, so each
facility name + county is matched to SDWIS community systems (fuzzy, like NY).

Stored: source_capacity = sum of well/intake pump capacities (overstates firm
capacity: no allowance for the largest unit being out of service or treatment
limits); peak_month_avg_day = highest month of total withdrawals / days, latest year
(stored as a system-level row so facilities matched to the same PWSID add up).
"""
from __future__ import annotations

import calendar
import io
import re
import zipfile
from difflib import SequenceMatcher

import pandas as pd

from .. import db
from ..util import fetch, to_mgd

SOURCE_ID = "in_swwf"
URL = "https://www.in.gov/dnr/static/water/swwf/IN-SWWF.zip"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug", "Sep", "Oct", "Nov", "Dec"]
COUNTIES = ("Adams|Allen|Bartholomew|Benton|Blackford|Boone|Brown|Carroll|Cass|Clark|Clay|Clinton|Crawford|"
            "Daviess|Dearborn|Decatur|DeKalb|Delaware|Dubois|Elkhart|Fayette|Floyd|Fountain|Franklin|Fulton|"
            "Gibson|Grant|Greene|Hamilton|Hancock|Harrison|Hendricks|Henry|Howard|Huntington|Jackson|Jasper|Jay|"
            "Jefferson|Jennings|Johnson|Knox|Kosciusko|LaGrange|Lake|LaPorte|Lawrence|Madison|Marion|Marshall|"
            "Martin|Miami|Monroe|Montgomery|Morgan|Newton|Noble|Ohio|Orange|Owen|Parke|Perry|Pike|Porter|Posey|"
            "Pulaski|Putnam|Randolph|Ripley|Rush|St. Joseph|Scott|Shelby|Spencer|Starke|Steuben|"
            "Sullivan|Switzerland|Tippecanoe|Tipton|Union|Vanderburgh|Vermillion|Vigo|Wabash|Warren|Warrick|"
            "Washington|Wayne|Wells|White|Whitley").split("|")
STOP = r"\b(city|town|of|the|water|works|department|dept|utility|utilities|company|co|inc|llc|corp|corporation|municipal|district|system|corp\.)\b"


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower())
    return " ".join(re.sub(STOP, " ", s).split())


def county_name(code) -> str | None:
    try:
        return COUNTIES[int(code) - 1]
    except (ValueError, IndexError, TypeError):
        return None


def load(zbytes: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    names = {n.lower(): n for n in z.namelist()}
    rd = lambda n: pd.read_excel(io.BytesIO(z.read(names[n]))) if n.endswith((".xls", ".xlsx")) else pd.read_csv(io.BytesIO(z.read(names[n])))
    fac = rd(next(n for n in names if n.startswith("fac")))
    wu = rd(next(n for n in names if n.startswith("wu")))
    fac.columns = [c.strip() for c in fac.columns]
    wu.columns = [c.strip() for c in wu.columns]
    return fac, wu


def summarize(fac: pd.DataFrame, wu: pd.DataFrame) -> pd.DataFrame:
    """One row per public-supply facility (name + county)."""
    fac = fac[fac["MWU Code"].astype(str).str.upper() == "PS"].copy()
    fac["fkey"] = fac["County"].astype(str) + ":" + fac["Facility"].astype(str).str.strip()
    cap = fac.groupby("fkey").agg(county=("County", "first"), facility=("Facility", "first"),
                                  gpm=("Capacity (GPM)", "sum"), sources=("Source ID", "count"),
                                  regnos=("RegNo", lambda s: sorted(set(int(x) for x in s))))
    reg2key = dict(zip(fac["RegNo"], fac["fkey"]))
    wu = wu[wu["MWU Code"].astype(str).str.upper() == "PS"].copy()
    year = int(wu["Year"].max())
    w = wu[wu["Year"] == year].copy()
    w["fkey"] = w["RegNo"].map(reg2key)
    months = [m for m in MONTHS if m in w.columns]
    monthly = w.groupby("fkey")[months].sum()
    days = [calendar.monthrange(year, i + 1)[1] for i in range(len(months))]
    avg_day = monthly.div(days, axis=1)                  # thousand gallons per day
    cap["peak_month_kgd"] = avg_day.max(axis=1)
    cap["peak_month"] = avg_day.idxmax(axis=1)
    cap["year"] = year
    return cap.reset_index()


def crosswalk(con, cap: pd.DataFrame, min_store: float = 0.6) -> int:
    systems = pd.read_sql("SELECT pwsid, name, county FROM systems WHERE state='IN'", con)
    systems["key"] = systems["name"].map(_norm)
    n = 0
    for f in cap.itertuples(index=False):
        key = _norm(f.facility)
        cname = county_name(f.county)
        cand = systems
        if cname:
            same = systems[systems["county"].fillna("").str.contains(cname, case=False, regex=False)]
            cand = same if len(same) else systems
        if not len(cand) or not key:
            continue
        scores = cand["key"].map(lambda k: SequenceMatcher(None, key, k).ratio())
        best = scores.idxmax()
        if float(scores[best]) >= min_store:
            con.execute("INSERT OR REPLACE INTO id_crosswalk(state, state_id, pwsid, method, confidence) "
                        "VALUES ('IN', ?, ?, 'name_county', ?)", (f.fkey, cand.at[best, "pwsid"], float(scores[best])))
            n += 1
    con.commit()
    return n


def run(con, *, refresh=False) -> dict:
    fac, wu = load(fetch(URL, refresh=refresh, binary=True))
    cap = summarize(fac, wu)
    db.clear_source(con, SOURCE_ID)
    con.execute("DELETE FROM id_crosswalk WHERE state='IN'")
    for f in cap.itertuples(index=False):
        common = dict(source_id=SOURCE_ID, state_id=f.fkey, source_url=URL)
        if f.gpm and f.gpm > 0:
            db.add_capacity(con, metric="source_capacity", value_mgd=to_mgd(f.gpm, "gpm"),
                            facility=f.facility, as_of=str(f.year), **common)
        if pd.notna(f.peak_month_kgd) and f.peak_month_kgd > 0:
            db.add_demand(con, metric="peak_month_avg_day", value_mgd=to_mgd(f.peak_month_kgd, "kgd"),
                          period=str(f.year), **common)  # system-level row; facilities matched to one PWSID add up
    matched = crosswalk(con, cap)
    attached = db.apply_crosswalk(con, "IN")
    con.commit()
    return {"facilities": len(cap), "year": int(cap["year"].max()), "crosswalk_candidates": matched,
            "attached_rows": attached,
            "sample": cap.sort_values("gpm", ascending=False).head(4)[["facility", "gpm", "peak_month_kgd"]].to_dict("records")}
