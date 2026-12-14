import io
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from wa import db
from wa.collectors import nc, nj, ny, sdwis
from wa.util import nc_local, num, pwsid, to_mgd

FIX = Path(__file__).parent / "fixtures"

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
    assert con.execute("SELECT COUNT(*) FROM capacity_obs WHERE source_id='nj_deficit_surplus' AND metric='firm_capacity'").fetchone()[0] == 1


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


def test_ky_parse_and_headroom(tmp_path):
    from wa.collectors import ky
    rec = ky.parse((FIX / "ky_wris.html").read_text())
    assert [p["design_mgd"] for p in rec["plants"]] == [25.0, 40.0, 20.0]
    assert rec["total_high"] == 72.264 and rec["modified"] == "2025-12-23"
    con = db.connect(tmp_path / "t.sqlite")
    con.execute("INSERT INTO systems(pwsid, name, state, population_served) VALUES ('KY0340250','KAW','KY',300000)")
    orig = ky.fetch
    ky.fetch = lambda url, refresh=False: (FIX / "ky_wris.html").read_text()
    try:
        st = ky.run(con)
    finally:
        ky.fetch = orig
    assert st["with_plants"] == 1
    h = con.execute("SELECT capacity_mgd, peak_mgd FROM headroom WHERE pwsid='KY0340250'").fetchone()
    assert h[0] == 85.0 and h[1] == 72.264


def test_indiana_summarize_and_crosswalk(tmp_path):
    import pandas as pd
    from wa.collectors import indiana
    fac = pd.DataFrame({"County": [1, 1, 1, 1], "RegNo": [708, 708, 5870, 311],
                        "MWU Code": ["PS", "PS", "PS", "IN"],
                        "Facility": ["Decatur Water Department"] * 3 + ["US Aggregates"],
                        "Source ID": ["1", "2", "1", "1"], "Capacity (GPM)": [1650, 1700, 475, 1200]})
    row = {"County": 1, "MWU Code": "PS", "Year": 2025, "Units": "TG"}
    months = {m: 3100.0 for m in indiana.MONTHS}
    wu = pd.DataFrame([{**row, "RegNo": 708, **months, "July": 6200.0}, {**row, "RegNo": 5870, **months}])
    cap = indiana.summarize(fac, wu)
    assert len(cap) == 1
    r = cap.iloc[0]
    assert r.gpm == 3825 and r.peak_month == "July"
    assert abs(r.peak_month_kgd - (6200 + 3100) / 31) < 1e-9
    con = db.connect(tmp_path / "t.sqlite")
    con.execute("INSERT INTO systems(pwsid, name, state, county) VALUES ('IN5201002','DECATUR WATER DEPT','IN','Adams')")
    con.execute("INSERT INTO systems(pwsid, name, state, county) VALUES ('IN5201003','BERNE WATER DEPT','IN','Adams')")
    assert indiana.crosswalk(con, cap) == 1
    assert con.execute("SELECT pwsid FROM id_crosswalk WHERE state='IN'").fetchone()[0] == "IN5201002"


def test_pa_load_dedupes_and_ids():
    from wa.collectors import pa
    df = pa.load((FIX / "pa_wuds.csv").read_text())
    assert len(df) == 2
    row = df[df.pwsid == "PA3060067"].iloc[0]
    assert row.peak_gpd == 1236870


def test_nj_allocation_limits():
    from wa.collectors import nj
    rec = nj.parse((FIX / "nj_0906001.html").read_text())
    assert abs(rec["monthly_limit_mgd"] - 2635 / (365 / 12)) < 1e-9
    assert abs(rec["yearly_limit_mgd"] - 20732 / 365) < 1e-9


def test_county_stress_match_and_screen(tmp_path):
    from wa.collectors import aware
    assert aware.county_key("St. Joseph County") == aware.county_key("Saint Joseph")
    con = db.connect(tmp_path / "t.sqlite")
    con.execute("INSERT INTO systems(pwsid, name, state, county, population_served) VALUES ('NJ0906001','JC','NJ','Hudson; Bergen',1)")
    csv = tmp_path / "cf.csv"
    csv.write_text("fips,state,county,cf_annual," + ",".join(aware.MONTHS) + "\n"
                   "34017,NJ,Hudson,0.3," + ",".join(["0.2"] * 6 + ["1.5"] + ["0.2"] * 5) + "\n"
                   "34003,NJ,Bergen,-1," + ",".join(["-1"] * 12) + "\n")
    st = aware.load(con, csv)
    assert st["systems_matched"] == 1
    row = con.execute("SELECT cf_max, cf_max_month FROM county_stress WHERE fips='34017'").fetchone()
    assert row[0] == 1.5 and row[1] == 7
    assert con.execute("SELECT cf_annual FROM county_stress WHERE fips='34003'").fetchone()[0] is None
    con.execute("INSERT INTO capacity_obs(pwsid,facility,metric,value_mgd,as_of,source_id,retrieved_at) VALUES ('NJ0906001','__system__','firm_capacity',10,'2024','nj_deficit_surplus','x')")
    con.execute("INSERT INTO demand_obs(pwsid,facility,metric,value_mgd,period,source_id,retrieved_at) VALUES ('NJ0906001','__system__','peak_month_avg_day',5,'2024-07','nj_deficit_surplus','x')")
    assert con.execute("SELECT screen FROM headroom").fetchone()[0] == "2 room in plant, stressed region"


def test_vt_yields_only_when_complete():
    from wa.collectors import vt
    assert vt.parse_yield("400 GPM") == pytest.approx(0.576)
    assert vt.parse_yield("1,440 GPD") == pytest.approx(0.00144)
    assert vt.parse_yield(None) is None
    hdr = "WSID,SystemName,SystemType,SystemStatus,FacilityName,FacilityID,FacilityStatus,Availability,PermittedYield\n"
    rows = ("VT0005004,MIDDLEBURY,C   ,A,WELL 3,WL003,A,P,400 GPM\n"
            "VT0005004,MIDDLEBURY,C   ,A,WELL 1,WL001,I,E,\n"
            "VT0005254,BARRE,C   ,A,DIX,IN001,A,P,2300 GPM\n"
            "VT0005254,BARRE,C   ,A,ORANGE,IN002,A,P,\n")
    d = vt.load(hdr + rows)
    assert set(d.WSID) == {"VT0005004", "VT0005254"} and len(d) == 3
