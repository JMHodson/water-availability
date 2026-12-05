"""EPA SDWIS master list of water systems, from ECHO's SDWA bulk download.

The zip holds several CSVs; we use the water system table and the geographic
areas table (for county served). Column names are looked up case-insensitively
with fallbacks, because ECHO has renamed columns before.
"""

from __future__ import annotations

import io
import zipfile

import pandas as pd

from ..util import fetch

ZIP_URL = "https://echo.epa.gov/files/echodownloads/SDWA_latest_downloads.zip"
SOURCE_ID = "sdwis_echo"


def _col(df: pd.DataFrame, *names: str) -> str | None:
    lower = {c.lower(): c for c in df.columns}
    for n in names:
        if n.lower() in lower:
            return lower[n.lower()]
    return None


def _read(zf: zipfile.ZipFile, stem: str) -> pd.DataFrame:
    name = next((n for n in zf.namelist() if stem.lower() in n.lower()), None)
    if name is None:
        raise FileNotFoundError(f"{stem} not found in SDWIS zip: {zf.namelist()}")
    with zf.open(name) as f:
        return pd.read_csv(f, dtype=str, low_memory=False, encoding_errors="replace")


def load_frames(zip_bytes: bytes) -> pd.DataFrame:
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    pws = _read(zf, "PUB_WATER_SYSTEMS")
    q = _col(pws, "SUBMISSIONYEARQUARTER")
    if q:  # keep the latest quarter only
        pws = pws[pws[q] == pws[q].max()]
    out = pd.DataFrame({
        "pwsid": pws[_col(pws, "PWSID")],
        "name": pws[_col(pws, "PWS_NAME")],
        "state": pws[_col(pws, "STATE_CODE", "PRIMACY_AGENCY_CODE")],
        "pws_type": pws[_col(pws, "PWS_TYPE_CODE")],
        "activity": pws[_col(pws, "PWS_ACTIVITY_CODE")],
        "population_served": pd.to_numeric(pws[_col(pws, "POPULATION_SERVED_COUNT")], errors="coerce"),
        "primary_source": pws[_col(pws, "PRIMARY_SOURCE_CODE", "GW_SW_CODE")],
        "owner_type": pws[_col(pws, "OWNER_TYPE_CODE")],
        "sdwis_as_of": pws[q] if q else None,
    })
    try:
        geo = _read(zf, "GEOGRAPHIC_AREAS")
        cc = _col(geo, "COUNTY_SERVED")
        if q and _col(geo, "SUBMISSIONYEARQUARTER"):
            geo = geo[geo[_col(geo, "SUBMISSIONYEARQUARTER")] == geo[_col(geo, "SUBMISSIONYEARQUARTER")].max()]
        if cc:
            county = (geo.dropna(subset=[cc]).groupby(_col(geo, "PWSID"))[cc]
                      .agg(lambda s: "; ".join(sorted(set(s)))))
            out["county"] = out["pwsid"].map(county)
    except FileNotFoundError:
        out["county"] = None
    # STATE_CODE is the mailing-address state, which can differ from the regulating state
    # (e.g. an Indiana-regulated system with a Kentucky office). Use the PWSID's state prefix.
    prefix = out["pwsid"].astype(str).str[:2]
    out["state"] = prefix.where(prefix.str.isalpha(), out["state"])
    return out.drop_duplicates("pwsid")


def run(con, *, states: list[str] | None = None, community_only: bool = True, refresh=False) -> int:
    data = fetch(ZIP_URL, binary=True, refresh=refresh, timeout=600)
    df = load_frames(data)
    if states:
        df = df[df["state"].isin([s.upper() for s in states])]
    if community_only:
        df = df[(df["pws_type"] == "CWS") & (df["activity"] == "A")]
    rows = df.where(pd.notna(df), None).to_dict("records")
    con.executemany(
        "INSERT OR REPLACE INTO systems(pwsid, name, state, pws_type, activity, population_served, "
        "primary_source, owner_type, county, sdwis_as_of) VALUES "
        "(:pwsid,:name,:state,:pws_type,:activity,:population_served,:primary_source,:owner_type,"
        ":county,:sdwis_as_of)",
        rows,
    )
    con.commit()
    return len(rows)
