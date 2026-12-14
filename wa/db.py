"""SQLite helpers: open the database, register sources, insert observations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).resolve().parent.parent / "schema.sql"

SOURCES = {
    "sdwis_echo": dict(state="US", name="EPA SDWIS via ECHO SDWA downloads",
                       url="https://echo.epa.gov/tools/data-downloads", method="A", cadence="quarterly"),
    "nj_deficit_surplus": dict(state="NJ", name="NJDEP Public Water System Deficit/Surplus",
                               url="https://www.nj.gov/dep/watersupply/pws.html", method="B", cadence="quarterly",
                               notes="Current peak = average day of highest month in last 5 years."),
    "nc_lwsp": dict(state="NC", name="NC DEQ Local Water Supply Plans",
                    url="https://www.ncwater.org/wudc/app/lwsp/search.php", method="B", cadence="annual"),
    "ny_dec_withdrawals": dict(state="NY", name="NYSDEC Water withdrawals by facility (2009+)",
                               url="https://data.ny.gov/d/94ue-tysy", method="A", cadence="annual",
                               notes="Facility = DEC program ID; needs crosswalk to PWSID."),
    "ca_ear": dict(state="CA", name="CA SWRCB electronic Annual Report (eAR)",
                   url="https://www.waterboards.ca.gov/drinking_water/certlic/drinkingwater/ear.html",
                   method="A", cadence="annual"),
    "ky_wris": dict(state="KY", name="Kentucky Infrastructure Authority WRIS Portal system pages",
                    url="https://wris.ky.gov/Portal/SysData", method="B", cadence="annual",
                    notes="Design capacity and high daily production per treatment plant; max_day sums plant highs."),
    "aware_us": dict(state="US", name="Argonne AWARE-US county water stress characterization factors (Lee et al. 2019)",
                     url="https://greet.es.anl.gov/aware", method="A", cadence="when Argonne updates",
                     notes="Annual and monthly county factors; 1 = U.S. average stress. Shipped as data/aware_us_cf.csv."),
    "vt_sources": dict(state="VT", name="Vermont ANR Public Water Sources (from VT SDWIS)",
                       url="https://geodata.vermont.gov/datasets/VTANR::public-water-sources-1", method="A",
                       cadence="as updated", notes="Permitted yield per source; no production or peak data."),
    "pa_wuds": dict(state="PA", name="PA DEP Water Use Data System: Water Use Report by Water Supplier",
                    url="https://www.pa.gov/agencies/dep/data-and-tools/reports/water-reports", method="A",
                    cadence="annual", notes="Peak day water use per PWS; no capacity in bulk."),
    "in_swwf": dict(state="IN", name="Indiana DNR Significant Water Withdrawal Facility data",
                    url="https://www.in.gov/dnr/water/water-availability-use-rights/significant-water-withdrawal-facility-data",
                    method="A", cadence="annual",
                    notes="Source (well/intake pump) capacity, not treatment; needs name+county crosswalk to PWSID."),
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path = "water_availability.sqlite") -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA.read_text())
    for sid, meta in SOURCES.items():
        con.execute(
            "INSERT OR REPLACE INTO sources(source_id, state, name, url, method, cadence, notes) "
            "VALUES (?,?,?,?,?,?,?)",
            (sid, meta["state"], meta["name"], meta.get("url"), meta.get("method"),
             meta.get("cadence"), meta.get("notes")),
        )
    con.commit()
    return con


def clear_source(con: sqlite3.Connection, source_id: str) -> None:
    """Remove a source's rows before reloading it, so reruns don't duplicate."""
    con.execute("DELETE FROM capacity_obs WHERE source_id = ?", (source_id,))
    con.execute("DELETE FROM demand_obs WHERE source_id = ?", (source_id,))


def add_capacity(con, *, source_id, metric, value_mgd, pwsid=None, state_id=None,
                 facility="__system__", as_of=None, source_url=None, retrieved_at=None):
    con.execute(
        "INSERT INTO capacity_obs(pwsid, state_id, facility, metric, value_mgd, as_of, source_id, "
        "source_url, retrieved_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (pwsid, state_id, facility, metric, float(value_mgd), as_of, source_id, source_url,
         retrieved_at or now()),
    )


def add_demand(con, *, source_id, metric, value_mgd, pwsid=None, state_id=None,
               facility="__system__", period=None, source_url=None, retrieved_at=None):
    con.execute(
        "INSERT INTO demand_obs(pwsid, state_id, facility, metric, value_mgd, period, source_id, "
        "source_url, retrieved_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (pwsid, state_id, facility, metric, float(value_mgd), period, source_id, source_url,
         retrieved_at or now()),
    )


def apply_crosswalk(con: sqlite3.Connection, state: str, min_confidence: float = 0.8) -> int:
    """Fill pwsid on observations whose state_id has a confident crosswalk entry."""
    n = 0
    for table in ("capacity_obs", "demand_obs"):
        cur = con.execute(
            f"UPDATE {table} SET pwsid = (SELECT x.pwsid FROM id_crosswalk x "
            f"  WHERE x.state = ? AND x.state_id = {table}.state_id AND x.confidence >= ?) "
            f"WHERE pwsid IS NULL AND source_id IN (SELECT source_id FROM sources WHERE state = ?)",
            (state, min_confidence, state),
        )
        n += cur.rowcount
    con.commit()
    return n
