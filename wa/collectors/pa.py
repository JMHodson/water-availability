"""Pennsylvania: DEP Water Use Data System (WUDS), "Water Use Report by Water Supplier".

The DEP report server exports the whole statewide report as CSV when given a year:
  http://cedatareporting.pa.gov/ReportServer?/Public/DEP/WUDS/SSRS/Water_Use_by_Water_Supplier
      &rs:Command=Render&rs:Format=CSV&P_REPORT_YEAR=2024
Columns include PUBLIC_WATER_SUPPLY_ID (7 digits; federal id = 'PA' + id), PEAK_WATER_USE_DATE,
PEAK_DAY_WATER_USE (gallons). One row per customer category, so the system values repeat.

Stored: max_day only. Pennsylvania publishes no capacity figure in bulk, so PA systems
show peak but no headroom until capacity comes from a records request or permits.
"""
from __future__ import annotations

import io

import pandas as pd

from .. import db
from ..util import fetch, to_mgd

SOURCE_ID = "pa_wuds"
URL = ("http://cedatareporting.pa.gov/ReportServer?/Public/DEP/WUDS/SSRS/Water_Use_by_Water_Supplier"
       "&rs:Command=Render&rs:Format=CSV&P_REPORT_YEAR={year}")


def load(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text.lstrip("﻿")), dtype=str)
    df.columns = [c.strip().upper() for c in df.columns]
    df = df[df["PUBLIC_WATER_SUPPLY_ID"].notna()].copy()
    df["pwsid"] = "PA" + df["PUBLIC_WATER_SUPPLY_ID"].str.strip().str.zfill(7)
    df["peak_gpd"] = pd.to_numeric(df["PEAK_DAY_WATER_USE"].str.replace(",", ""), errors="coerce")
    df = df.sort_values("peak_gpd", ascending=False).drop_duplicates("pwsid")
    return df[["pwsid", "PRIMARY_FACILITY", "COUNTY", "REPORT_YEAR", "PEAK_WATER_USE_DATE", "peak_gpd"]]


def run(con, *, year: int, refresh=False, lookback: int = 2) -> dict:
    last_err = None
    for y in range(year, year - lookback - 1, -1):
        url = URL.format(year=y)
        try:
            text = fetch(url, refresh=refresh)
            df = load(text)
        except Exception as e:  # year not published yet, or server error
            last_err = e
            continue
        if len(df):
            break
    else:
        raise RuntimeError(f"no PA WUDS report for {year}..{year - lookback}: {last_err}")
    db.clear_source(con, SOURCE_ID)
    known = {r[0] for r in con.execute("SELECT pwsid FROM systems WHERE state='PA'")}
    n = 0
    for r in df.itertuples(index=False):
        if pd.isna(r.peak_gpd) or r.peak_gpd <= 0:
            continue
        db.add_demand(con, source_id=SOURCE_ID, metric="max_day", value_mgd=to_mgd(r.peak_gpd, "gpd"),
                      pwsid=r.pwsid, state_id=r.pwsid[2:], period=str(y), source_url=url)
        n += 1
    con.commit()
    return {"year": y, "suppliers": len(df), "peak_rows": n,
            "matched_to_community_systems": int(df["pwsid"].isin(known).sum()),
            "sample": df.head(3)[["pwsid", "PRIMARY_FACILITY", "peak_gpd"]].to_dict("records")}
