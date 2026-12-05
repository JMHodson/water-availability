import io
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from wa import db
from wa.collectors import nc, nj, ny, sdwis
from wa.util import nc_local, num, pwsid, to_mgd

FX = Path(__file__).parent / "fixtures"


@pytest.fixture
def con(tmp_path):
    return db.connect(tmp_path / "t.sqlite")


def test_units_and_ids():
    assert to_mgd(1000, "gpm") == pytest.approx(1.44)
    assert to_mgd(1, "cfs") == pytest.approx(0.646317)
    assert num("1,524.579 MGD") == 1524.579 and num("N/A") is None
    assert pwsid("NJ", "0906001") == "NJ0906001"
    assert pwsid("NC", "03-63-020") == "NC0363020"
    assert pwsid("CA", "CA1910067") == "CA1910067"
    assert nc_local("NC0363020") == "03-63-020"


def test_nj_parse():
    rec = nj.parse((FX / "nj_0906001.html").read_text())
    assert rec["firm_capacity_mgd"] == 87.5
    assert rec["current_peak_mgd"] == 49.18
    assert rec["peak_period"] == "2022-07"
    assert rec["committed_peak_mgd"] == 12.725
    assert rec["total_peak_mgd"] == 61.905
    assert rec["as_of"] == "2024-12-13"


def test_nc_parse():
    rec = nc.parse((FX / "nc_lwsp.html").read_text(), 2025)
    assert rec["annual_max_day"] == 3.105 and rec["annual_max_month"] == "Jun"
    assert rec["monthly_avg_day"]["Jan"] == 0.9425
    assert [p["permitted_mgd"] for p in rec["plants"]] == [4.0, 2.5]


def test_ny_load_filters_public_supply():
    df = ny.load((FX / "ny_withdrawals.csv").read_text())
    assert set(df["program_id"]) == {"WWR0000012"}
    assert df["maximum_day_withdrawal_mgd"].max() == 1.7


def _sdwis_zip():
    pws = pd.DataFrame({
        "SUBMISSIONYEARQUARTER": ["2026Q3"] * 3 + ["2026Q2"],
        "PWSID": ["NJ0906001", "NC0363020", "NJ0000001", "NJ0906001"],
        "PWS_NAME": ["JERSEY CITY MUA", "ABERDEEN", "CAMP X", "OLD"],
        "STATE_CODE": ["NJ", "NC", "NJ", "NJ"],
        "PWS_TYPE_CODE": ["CWS", "CWS", "TNCWS", "CWS"],
        "PWS_ACTIVITY_CODE": ["A", "A", "A", "A"],
        "POPULATION_SERVED_COUNT": ["262000", "8000", "50", "1"],
        "PRIMARY_SOURCE_CODE": ["SW", "GW", "GW", "SW"],
        "OWNER_TYPE_CODE": ["L", "L", "P", "L"],
    })
    geo = pd.DataFrame({"SUBMISSIONYEARQUARTER": ["2026Q3"], "PWSID": ["NJ0906001"], "COUNTY_SERVED": ["Hudson"]})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SDWA_PUB_WATER_SYSTEMS.csv", pws.to_csv(index=False))
        z.writestr("SDWA_GEOGRAPHIC_AREAS.csv", geo.to_csv(index=False))
    return buf.getvalue()


def test_sdwis_and_headroom_end_to_end(con, monkeypatch):
    monkeypatch.setattr(sdwis, "fetch", lambda *a, **k: _sdwis_zip())
    assert sdwis.run(con, states=["NJ", "NC"]) == 2  # transient system and old quarter dropped
    assert con.execute("SELECT county FROM systems WHERE pwsid='NJ0906001'").fetchone()[0] == "Hudson"

    monkeypatch.setattr(nj, "fetch", lambda url, **k: (FX / "nj_0906001.html").read_text())
    assert nj.run(con)["capacity"] == 1
    monkeypatch.setattr(nc, "fetch", lambda url, **k: (FX / "nc_lwsp.html").read_text())
    assert nc.run(con, year=2025)["plants"] == 2

    h = {r["pwsid"]: dict(r) for r in con.execute("SELECT * FROM headroom")}
    assert h["NJ0906001"]["capacity_mgd"] == 87.5
    assert h["NJ0906001"]["peak_metric"] == "peak_month_avg_day"
    assert h["NJ0906001"]["peak_to_capacity"] == pytest.approx(49.18 / 87.5, abs=1e-3)
    assert h["NC0363020"]["capacity_mgd"] == 6.5          # two plants summed
    assert h["NC0363020"]["peak_mgd"] == 3.105
    assert h["NC0363020"]["headroom_mgd"] == pytest.approx(3.395)

    # rerun does not duplicate
    nj.run(con)
    assert con.execute("SELECT COUNT(*) FROM capacity_obs WHERE source_id='nj_deficit_surplus'").fetchone()[0] == 1


def test_ny_crosswalk(con):
    con.execute("INSERT INTO systems(pwsid,name,state,county) VALUES ('NY5403410','BOLTON POINT MUNICIPAL WATER SYSTEM','NY','Tompkins')")
    df = ny.load((FX / "ny_withdrawals.csv").read_text())
    fac = df[["program_id", "facility_name", "county"]].drop_duplicates("program_id")
    assert ny.crosswalk(con, fac) == 1
    row = con.execute("SELECT pwsid, confidence FROM id_crosswalk").fetchone()
    assert row[0] == "NY5403410" and row[1] >= 0.8


def test_nc_falls_back_past_draft_year(con, monkeypatch):
    con.execute("INSERT INTO systems(pwsid,name,state,population_served) VALUES ('NC0392010','RALEIGH','NC',600000)")
    pages = {"2025": (FX / "nc_draft.html").read_text(), "2024": (FX / "nc_lwsp.html").read_text()}
    monkeypatch.setattr(nc, "fetch", lambda url, **k: pages.get(url.rsplit("=", 1)[1]))
    stats = nc.run(con, year=2025)
    assert stats["by_year"] == {2024: 1}
    row = con.execute("SELECT period FROM demand_obs WHERE pwsid='NC0392010'").fetchone()
    assert row[0] == "2024"


def test_nc_header_with_line_breaks():
    html = (FX / "nc_lwsp_br.html").read_text()
    assert nc.has_plan(html)
    rec = nc.parse(html, 2024)
    assert rec["annual_max_day"] == 3.105 and len(rec["plants"]) == 2


def test_nc_nested_layout_and_wastewater_table_ignored():
    rec = nc.parse((FX / "nc_lwsp_nested.html").read_text(), 2024)
    assert [p["name"] for p in rec["plants"]] == ["North WTP", "South WTP"]
    assert rec["annual_max_day"] == 3.105


def test_headroom_flags_over_capacity(con):
    con.execute("INSERT INTO systems(pwsid,name,state,primary_source) VALUES ('NJ0000009','X','NJ','GW')")
    db.add_capacity(con, source_id="nj_deficit_surplus", metric="firm_capacity", value_mgd=1.0, pwsid="NJ0000009")
    db.add_demand(con, source_id="nj_deficit_surplus", metric="peak_month_avg_day", value_mgd=1.3, pwsid="NJ0000009")
    flag = con.execute("SELECT check_flag FROM headroom WHERE pwsid='NJ0000009'").fetchone()[0]
    assert flag.startswith("firm-capacity deficit")


def test_nc_purchases_added_to_capacity(con, monkeypatch):
    con.execute("INSERT INTO systems(pwsid,name,state,primary_source) VALUES ('NC0235030','FRANKLIN CO','NC','SWP')")
    rec = nc.parse((FX / "nc_lwsp_purchase.html").read_text(), 2025)
    assert [b["contract_mgd"] for b in rec["purchases"]] == [3.45, 0.4, 0.667, 0.0]
    assert rec["available_supply"] == 5.517
    monkeypatch.setattr(nc, "fetch", lambda url, **k: (FX / "nc_lwsp_purchase.html").read_text())
    nc.run(con, year=2025)
    h = dict(con.execute("SELECT * FROM headroom WHERE pwsid='NC0235030'").fetchone())
    assert h["treatment_mgd"] == 1.0
    assert h["purchase_mgd"] == pytest.approx(4.517)
    assert h["capacity_mgd"] == pytest.approx(5.517)
    assert h["peak_to_capacity"] == pytest.approx(3.997 / 5.517, abs=1e-3)
    assert h["check_flag"] is None
