"""Command line: build or refresh the database.

  python -m wa.cli systems --states NJ NC NY CA
  python -m wa.cli nj [--limit 20]
  python -m wa.cli nc --year 2025 [--limit 20]
  python -m wa.cli ny
  python -m wa.cli ca-inspect path/to/ear_2023.xlsx
  python -m wa.cli ca path/to/ear_2023.xlsx --year 2023 --mapping ca_mapping.json
  python -m wa.cli pilot              # systems + NJ + NC + NY
  python -m wa.cli export             # CSVs of headroom and coverage into ./out
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from . import db
from .collectors import aware, ca, indiana, ky, nc, nj, ny, pa, sdwis, vt

PILOT = ["NJ", "NC", "NY", "CA", "KY", "IN", "PA", "VT"]


def coverage(con) -> pd.DataFrame:
    return pd.read_sql(
        """
        SELECT s.state,
               COUNT(*) AS community_systems,
               SUM(c.pwsid IS NOT NULL) AS with_capacity,
               SUM(p.pwsid IS NOT NULL) AS with_peak,
               SUM(c.pwsid IS NOT NULL AND p.pwsid IS NOT NULL) AS with_both,
               SUM(s.population_served) AS population,
               SUM(CASE WHEN c.pwsid IS NOT NULL AND p.pwsid IS NOT NULL THEN s.population_served END)
                   AS population_with_both
        FROM systems s
        LEFT JOIN system_capacity c ON c.pwsid = s.pwsid
        LEFT JOIN system_peak p ON p.pwsid = s.pwsid
        GROUP BY s.state ORDER BY s.state
        """, con)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wa")
    ap.add_argument("--db", default="water_availability.sqlite")
    ap.add_argument("--refresh", action="store_true", help="ignore the download cache")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("systems"); s.add_argument("--states", nargs="*", default=PILOT)
    s = sub.add_parser("nj"); s.add_argument("--limit", type=int)
    s = sub.add_parser("nc"); s.add_argument("--year", type=int, required=True); s.add_argument("--limit", type=int)
    sub.add_parser("ny")
    s = sub.add_parser("ky"); s.add_argument("--limit", type=int)
    sub.add_parser("in")
    sub.add_parser("stress")
    s = sub.add_parser("pa"); s.add_argument("--year", type=int, default=2025)
    s = sub.add_parser("ca-inspect"); s.add_argument("path")
    s = sub.add_parser("ca"); s.add_argument("path"); s.add_argument("--year", type=int, required=True)
    s.add_argument("--mapping", required=True)
    s = sub.add_parser("pilot"); s.add_argument("--nc-year", type=int, default=2025); s.add_argument("--limit", type=int)
    s = sub.add_parser("export"); s.add_argument("--out", default="out")
    a = ap.parse_args(argv)

    if a.cmd == "ca-inspect":
        print("\n".join(ca.inspect(a.path)))
        return

    con = db.connect(a.db)
    if a.cmd == "systems":
        print("systems:", sdwis.run(con, states=a.states, refresh=a.refresh))
    elif a.cmd == "nj":
        print("NJ:", nj.run(con, refresh=a.refresh, limit=a.limit))
    elif a.cmd == "nc":
        print("NC:", nc.run(con, year=a.year, refresh=a.refresh, limit=a.limit))
    elif a.cmd == "ny":
        print("NY:", ny.run(con, refresh=a.refresh))
    elif a.cmd == "ky":
        print("KY:", ky.run(con, refresh=a.refresh, limit=a.limit))
    elif a.cmd == "stress":
        print("AWARE:", aware.load(con))
    elif a.cmd == "pa":
        print("PA:", pa.run(con, year=a.year, refresh=a.refresh))
    elif a.cmd == "in":
        print("IN:", indiana.run(con, refresh=a.refresh))
    elif a.cmd == "ca":
        print("CA:", ca.run(con, path=a.path, year=a.year, mapping=json.loads(Path(a.mapping).read_text())))
    elif a.cmd == "pilot":
        print("systems:", sdwis.run(con, states=PILOT, refresh=a.refresh))
        # One state's site going down (NY's dataset returned 410 Gone in Dec 2026)
        # should not lose a two-hour run, so every state collector is guarded.
        for name, fn in (("NJ", lambda: nj.run(con, refresh=a.refresh, limit=a.limit)),
                         ("NC", lambda: nc.run(con, year=a.nc_year, refresh=a.refresh, limit=a.limit)),
                         ("NY", lambda: ny.run(con, refresh=a.refresh)),
                         ("KY", lambda: ky.run(con, refresh=a.refresh, limit=a.limit)),
                         ("IN", lambda: indiana.run(con, refresh=a.refresh)),
                         ("PA", lambda: pa.run(con, year=a.nc_year, refresh=a.refresh)),
                         ("VT", lambda: vt.run(con, refresh=a.refresh))):
            try:
                print(f"{name}:", fn())
            except Exception as e:
                print(f"{name}: FAILED {type(e).__name__}: {e}")
        print("AWARE:", aware.load(con))
        print(coverage(con).to_string(index=False))
    elif a.cmd == "export":
        out = Path(a.out); out.mkdir(exist_ok=True)
        pd.read_sql("SELECT * FROM headroom ORDER BY state, peak_to_capacity DESC", con).to_csv(
            out / "headroom.csv", index=False)
        coverage(con).to_csv(out / "coverage.csv", index=False)
        print(f"wrote {out}/headroom.csv and {out}/coverage.csv")


if __name__ == "__main__":
    main()
