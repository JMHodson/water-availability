# Water-Availability

A database of **public water system capacity vs. peak demand**, built for screening data center sites. It answers one question per community water system: *how much daily capacity is left on the system's peak day?*

It grew out of an LBNL working paper on data center water use. That paper found peak demand against treatment design capacity, not annual volume, is the binding local constraint. The only national data on that ratio dates from EPA's 2006 survey, and it is anonymized. This repo rebuilds it from current state sources.

## Pilot status

| State | Source | Capacity | Peak demand | Join to federal PWSID |
|---|---|---|---|---|
| NJ | NJDEP Deficit/Surplus pages | Firm capacity (largest unit out of service) | Average day of peak month, last 5 yrs | Direct |
| NC | DEQ Local Water Supply Plans | Permitted capacity per treatment plant | Max day (largest monthly max day) | Direct |
| NY | DEC water withdrawals open data | Not in this table (in per-facility PDFs) | Max-day withdrawal | Fuzzy name + county crosswalk |
| CA | SWRCB eAR flat files | Not yet | Max day | Direct; **column mapping must be confirmed per year** |

The parsers are tested against fixtures that copy the live page layouts as described by the sources (December 2026). They have **not yet been run against the live sites**. Run the workflow with `limit = 20` first, and check the output against a few systems by hand.

## How it fits together

```
EPA SDWIS (ECHO bulk zip)  ->  systems           (master list, keyed by PWSID)
State sources              ->  capacity_obs      (each row: value, metric, as-of, source URL, retrieved-at)
                           ->  demand_obs
NY program IDs             ->  id_crosswalk      (confidence-scored; >= 0.8 is attached automatically)
Views                      ->  system_capacity, system_peak, headroom
```

Metrics are kept distinct because they are not interchangeable:

- capacity: `firm_capacity` > `permitted_capacity` > `design_capacity` (preferred in that order); `source_capacity` (well/intake capability) is stored but kept out of headroom
- peak: `max_day` > `peak_month_avg_day`

`headroom` shows `peak_to_capacity` and `headroom_mgd` for every system that has both a capacity and a peak figure.

## Running it

**On GitHub (recommended).** Go to Actions → collect → Run workflow. GitHub's servers can reach the state websites. The run attaches `water_availability.sqlite` and `out/headroom.csv` / `out/coverage.csv` as an artifact. It also runs quarterly on its own. Set a repository variable `WA_USER_AGENT` with a contact email so state webmasters can reach you.

**Locally.**
```bash
pip install -e ".[dev]"
pytest -q
python -m wa.cli pilot --limit 20      # quick test: 20 largest systems per state
python -m wa.cli export                # out/headroom.csv, out/coverage.csv
```

**California** needs one manual step per eAR year. Download the year's eAR file from the Water Boards' Drinking Water Program data repository, then:
```bash
python -m wa.cli ca-inspect ear_2023.xlsx          # lists max-day / capacity-like columns
cp ca_mapping.example.json ca_mapping.json         # fill in the real column names
python -m wa.cli ca ear_2023.xlsx --year 2023 --mapping ca_mapping.json
```

Downloads are cached in `.cache/`, and live requests are spaced one second apart (`WA_DELAY`). Re-running a collector replaces that source's rows; it never duplicates them.

## Adding a state

1. Add a module in `wa/collectors/` with a pure `parse()` or `load()` function and a `run(con, ...)` that calls `db.add_capacity` / `db.add_demand`.
2. Register the source in `wa/db.py` `SOURCES`.
3. Save a sample page or file in `tests/fixtures/` and add a test.

`docs/sources.md` lists the method for every state. The records-request states have a template in `docs/records-request-template.md`.
