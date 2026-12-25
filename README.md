# Water-Availability

A database of **public water system capacity vs. peak demand**, built for screening data center sites. It answers one question per community water system: *how much daily capacity is left on the system's peak day?*

It grew out of an LBNL working paper on data center water use. That paper found peak demand against treatment design capacity, not annual volume, is the binding local constraint. The only national data on that ratio dates from EPA's 2006 survey, and it is anonymized. This repo rebuilds it from current state sources.

## Status by state

| State | Source | Capacity | Peak demand | Join to federal PWSID |
|---|---|---|---|---|
| NJ | NJDEP Deficit/Surplus pages | Firm capacity (largest unit out of service) | Average day of peak month, last 5 yrs | Direct |
| NC | DEQ Local Water Supply Plans | Permitted capacity per treatment plant, plus contracted purchases | Max day (largest monthly max day) | Direct |
| KY | KIA WRIS Portal system pages | Design capacity per treatment plant | Max day (sum of each plant's highest day) | Direct |
| IN | DNR Significant Water Withdrawal Facility data | Source capacity only (sum of well/intake pumps) | Average day of peak month | Fuzzy name + county crosswalk |
| PA | DEP Water Use Data System, "Water Use by Water Supplier" | None in bulk (records request needed) | Peak day | Direct |
| VT | ANR Public Water Sources open data | Permitted yield per source (only where every active source has one) | None published (records request drafted) | Direct |
| NY | DEC water withdrawals open data | Not in this table (in per-facility PDFs) | Max-day withdrawal | Fuzzy name + county crosswalk |
| CA | SWRCB eAR flat files | Not yet | Max day | Direct; **column mapping must be confirmed per year** |

All collectors have been run against the live sites through the GitHub workflow. Washington was checked and left out: DOH's bulk downloads give approved connections and source lists, but no capacity or production volumes. Records-request drafts for Colorado, Texas, Nebraska and Virginia are in `docs/requests/`.

Caveats worth knowing when reading `headroom.csv`:
- **IN** uses pump capacity, which overstates what a system can deliver (no allowance for a pump being down or treatment limits), so Indiana headroom is optimistic.
- **KY** peak adds each plant's own highest day; for multi-plant systems those days may not coincide, so Kentucky peak is conservative (high). Some large systems (for example Louisville Water) report no plants in WRIS and drop out.
- **NJ** systems over capacity are deficits NJDEP itself reports.

## Regional water stress (the source side)

Plant headroom says whether a utility's infrastructure has room; it says nothing about whether the river or aquifer does. Each system is therefore matched to its county's **AWARE-US water stress factor** (Argonne, Lee et al. 2019), the county scarcity factor the LBNL data center water manuscript uses. 1 = U.S. average stress per liter consumed; 10 = ten times that; the scale tops out at 100. `headroom.csv` carries the annual factor and the worst month, plus a `screen` column:

1. room in plant, low regional stress (worst month below 1)
2. room in plant, stressed region
3. tight plant (peak at or above 80% of capacity), low regional stress
4. tight plant, stressed region

`screen` is blank where the capacity figure isn't reliable (pump-only, zero, or likely data error). A worst month of 100 usually means modeled availability in a low-flow month is near zero, so read it as "seasonally very dry" rather than a precise number.

New Jersey rows also carry the state **allocation limit** (withdrawal permit plus purchase contracts) and `peak_to_allocation`, a second source-side check.

The factors ship as `data/aware_us_cf.csv`. Argonne's site blocks automated downloads; to update, download `AWARE_US_CF.xlsx` from https://greet.es.anl.gov/aware and run `python -m wa.collectors.aware AWARE_US_CF.xlsx`.

## How it fits together

```
EPA SDWIS (ECHO bulk zip)  ->  systems           (master list, keyed by PWSID)
State sources              ->  capacity_obs      (each row: value, metric, as-of, source URL, retrieved-at)
                           ->  demand_obs
NY/IN facility IDs         ->  id_crosswalk      (confidence-scored; >= 0.8 is attached automatically)
Views                      ->  system_capacity, system_peak, headroom
```

Metrics are kept distinct because they are not interchangeable:

- capacity: `firm_capacity` > `permitted_capacity` > `design_capacity` (preferred in that order); `source_capacity` (well/intake capability) is used only when nothing better exists (Indiana); `purchase_contract` amounts are added to treatment capacity
- peak: `max_day` > `peak_month_avg_day`

`headroom` shows `peak_to_capacity` and `headroom_mgd` for every system that has both a capacity and a peak figure.

## Running it

**On GitHub (recommended).** Go to Actions → collect → Run workflow. GitHub's servers can reach the state websites. The run attaches `water_availability.sqlite` and `out/headroom.csv` / `out/coverage.csv` as an artifact. Full runs (limit left blank, and the quarterly runs) also commit the two CSVs to `results/`, so the latest table is always in the repo; quick test runs with a limit don't touch `results/`. It also runs quarterly on its own. Set a repository variable `WA_USER_AGENT` with a contact email so state webmasters can reach you.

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
