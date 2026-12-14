-- Water-Availability database schema (SQLite)
-- Every number carries its source, the period it describes, and when it was retrieved.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    source_id     TEXT PRIMARY KEY,          -- e.g. 'nj_deficit_surplus'
    state         TEXT NOT NULL,             -- two-letter code, 'US' for national
    name          TEXT NOT NULL,
    url           TEXT,
    method        TEXT,                      -- A..F, see docs/sources.md
    cadence       TEXT,
    notes         TEXT
);

-- Master list of public water systems, from EPA SDWIS (via ECHO downloads).
CREATE TABLE IF NOT EXISTS systems (
    pwsid               TEXT PRIMARY KEY,    -- federal form: two-letter state + 7 digits, e.g. NJ0906001
    name                TEXT,
    state               TEXT,
    pws_type            TEXT,                -- CWS, NTNCWS, TNCWS
    activity            TEXT,                -- A = active
    population_served   INTEGER,
    primary_source      TEXT,                -- GW, SW, GWP, SWP, ...
    owner_type          TEXT,
    county              TEXT,
    county_fips         TEXT,                -- matched to county_stress by state + county name
    sdwis_as_of         TEXT
);

-- Capacity observations. One row per facility (or system total) per source per as-of date.
CREATE TABLE IF NOT EXISTS capacity_obs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    pwsid           TEXT,                    -- may be NULL until crosswalked (see id_crosswalk)
    state_id        TEXT,                    -- the identifier the source itself uses
    facility        TEXT,                    -- plant/source name, or '__system__' for a system total
    metric          TEXT NOT NULL CHECK (metric IN (
                        'firm_capacity',      -- capacity with largest unit out of service (NJ)
                        'permitted_capacity', -- capacity in the state permit/approval (NC)
                        'design_capacity',    -- engineering design capacity
                        'source_capacity',    -- well/intake capability, not treatment
                        'purchase_contract',  -- contracted purchase from another system (NC)
                        'available_supply',   -- the state plan's own total available supply (NC)
                        'allocation_monthly', -- permitted withdrawal + contract limit, monthly, as avg MGD over the month (NJ)
                        'allocation_annual'   -- same, yearly limit as avg MGD over the year (NJ)
                    )),
    value_mgd       REAL NOT NULL,
    as_of           TEXT,                    -- date the source says the figure applies
    source_id       TEXT NOT NULL REFERENCES sources(source_id),
    source_url      TEXT,
    retrieved_at    TEXT NOT NULL
);

-- Demand observations.
CREATE TABLE IF NOT EXISTS demand_obs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    pwsid           TEXT,
    state_id        TEXT,
    facility        TEXT,
    metric          TEXT NOT NULL CHECK (metric IN (
                        'max_day',            -- single highest day
                        'peak_month_avg_day', -- average day of the highest month (NJ 'current peak')
                        'committed_peak',     -- approved but unbuilt demand (NJ)
                        'avg_day'             -- annual average day
                    )),
    value_mgd       REAL NOT NULL,
    period          TEXT,                    -- 'YYYY' or 'YYYY-MM' the figure describes
    source_id       TEXT NOT NULL REFERENCES sources(source_id),
    source_url      TEXT,
    retrieved_at    TEXT NOT NULL
);

-- Maps state-specific identifiers (e.g. NY DEC program IDs) to federal PWSIDs.
-- County water stress: AWARE-US characterization factors (Argonne; Lee et al. 2019), the same
-- county scarcity factors the LBNL data center water manuscript uses. A factor of 1 means
-- consuming a liter there causes as much water stress as the U.S. consumption-weighted average;
-- 10 means ten times as much; the scale tops out at 100. Monthly factors show seasonal stress.
CREATE TABLE IF NOT EXISTS county_stress (
    fips            TEXT PRIMARY KEY,
    state           TEXT NOT NULL,
    county          TEXT NOT NULL,
    county_key      TEXT NOT NULL,           -- normalized name for matching SDWIS county names
    cf_annual       REAL,
    cf_max          REAL,                    -- worst month
    cf_max_month    INTEGER,
    cf_01 REAL, cf_02 REAL, cf_03 REAL, cf_04 REAL, cf_05 REAL, cf_06 REAL,
    cf_07 REAL, cf_08 REAL, cf_09 REAL, cf_10 REAL, cf_11 REAL, cf_12 REAL,
    source_id       TEXT NOT NULL REFERENCES sources(source_id)
);
CREATE INDEX IF NOT EXISTS county_stress_key ON county_stress(state, county_key);

CREATE TABLE IF NOT EXISTS id_crosswalk (
    state           TEXT NOT NULL,
    state_id        TEXT NOT NULL,
    pwsid           TEXT NOT NULL,
    method          TEXT NOT NULL,           -- 'format', 'name_county', 'manual'
    confidence      REAL NOT NULL,           -- 0..1
    PRIMARY KEY (state, state_id)
);

CREATE INDEX IF NOT EXISTS ix_cap_pwsid ON capacity_obs(pwsid);
CREATE INDEX IF NOT EXISTS ix_dem_pwsid ON demand_obs(pwsid);

-- System-level capacity: treatment capacity (firm > permitted > design, latest as_of per source,
-- plant rows summed) plus contracted purchases from the same source and as_of.
-- Source capability and plan 'available supply' are stored but not added here.
DROP VIEW IF EXISTS system_capacity;
CREATE VIEW system_capacity AS
WITH ranked AS (
    SELECT pwsid, metric, source_id, COALESCE(as_of, '') AS as_of, value_mgd, facility,
           CASE metric WHEN 'firm_capacity' THEN 1 WHEN 'permitted_capacity' THEN 2
                       WHEN 'design_capacity' THEN 3 WHEN 'source_capacity' THEN 4 END AS pref
    FROM capacity_obs
    WHERE pwsid IS NOT NULL
      AND metric IN ('firm_capacity', 'permitted_capacity', 'design_capacity', 'source_capacity')
),
latest AS (
    SELECT pwsid, metric, source_id, MAX(as_of) AS as_of FROM ranked GROUP BY pwsid, metric, source_id
),
totals AS (
    SELECT r.pwsid, r.metric, r.source_id, r.as_of, MIN(r.pref) AS pref,
           CASE WHEN SUM(r.facility = '__system__') > 0
                THEN MAX(CASE WHEN r.facility = '__system__' THEN r.value_mgd END)
                ELSE SUM(r.value_mgd) END AS treatment_mgd
    FROM ranked r JOIN latest l
      ON r.pwsid = l.pwsid AND r.metric = l.metric AND r.source_id = l.source_id AND r.as_of = l.as_of
    GROUP BY r.pwsid, r.metric, r.source_id, r.as_of
),
best AS (
    SELECT * FROM totals t WHERE pref = (SELECT MIN(pref) FROM totals t2 WHERE t2.pwsid = t.pwsid)
),
purchases AS (
    SELECT pwsid, source_id, COALESCE(as_of, '') AS as_of, SUM(value_mgd) AS purchase_mgd
    FROM capacity_obs WHERE metric = 'purchase_contract' AND pwsid IS NOT NULL
    GROUP BY pwsid, source_id, COALESCE(as_of, '')
)
SELECT b.pwsid, b.metric, b.source_id, NULLIF(b.as_of, '') AS as_of,
       b.treatment_mgd, COALESCE(p.purchase_mgd, 0) AS purchase_mgd,
       b.treatment_mgd + COALESCE(p.purchase_mgd, 0) AS capacity_mgd
FROM best b
LEFT JOIN purchases p ON p.pwsid = b.pwsid AND p.source_id = b.source_id AND p.as_of = b.as_of;

-- System-level peak demand: most recent period, preferring true max day over peak-month average.
DROP VIEW IF EXISTS system_peak;
CREATE VIEW system_peak AS
WITH sys AS (
    SELECT pwsid, metric, source_id, period, SUM(value_mgd) AS value_mgd,
           CASE metric WHEN 'max_day' THEN 1 WHEN 'peak_month_avg_day' THEN 2 ELSE 9 END AS pref
    FROM demand_obs
    WHERE pwsid IS NOT NULL AND metric IN ('max_day', 'peak_month_avg_day')
      AND (facility IS NULL OR facility = '__system__')
    GROUP BY pwsid, metric, source_id, period
)
SELECT pwsid, metric, source_id, period, value_mgd AS peak_mgd
FROM sys s
WHERE pref = (SELECT MIN(pref) FROM sys s2 WHERE s2.pwsid = s.pwsid)
  AND COALESCE(period, '') = (SELECT MAX(COALESCE(period, '')) FROM sys s3
                              WHERE s3.pwsid = s.pwsid AND s3.pref = s.pref);

-- The headline table: capacity vs. peak for each system that has both.
DROP VIEW IF EXISTS headroom;
CREATE VIEW headroom AS
SELECT s.pwsid, s.name, s.state, s.county, s.population_served, s.primary_source,
       c.capacity_mgd, c.treatment_mgd, c.purchase_mgd, c.metric AS capacity_metric, c.source_id AS capacity_source, c.as_of AS capacity_as_of,
       p.peak_mgd, p.metric AS peak_metric, p.source_id AS peak_source, p.period AS peak_period,
       ROUND(p.peak_mgd / NULLIF(c.capacity_mgd, 0), 3) AS peak_to_capacity,
       ROUND(c.capacity_mgd - p.peak_mgd, 3) AS headroom_mgd,
       -- Source-side limit (NJ): the water allocation permit plus purchase contracts.
       -- NJ peak is a peak-month average day, so it compares directly with the monthly limit.
       ROUND(a.allocation_monthly_mgd, 3) AS allocation_monthly_mgd,
       ROUND(a.allocation_annual_mgd, 3) AS allocation_annual_mgd,
       CASE WHEN p.metric = 'peak_month_avg_day'
            THEN ROUND(p.peak_mgd / NULLIF(a.allocation_monthly_mgd, 0), 3) END AS peak_to_allocation,
       -- Regional side: county water stress (AWARE-US; 1 = U.S. average, higher = more stressed)
       s.county_fips,
       ROUND(w.cf_annual, 3) AS county_stress_annual,
       ROUND(w.cf_max, 3) AS county_stress_worst_month,
       w.cf_max_month AS county_stress_worst_month_no,
       CASE
         WHEN w.cf_max IS NULL THEN NULL
         WHEN NOT (c.capacity_mgd > 0) OR c.metric = 'source_capacity'
              OR (p.peak_mgd > 3 * c.capacity_mgd) THEN NULL
         WHEN p.peak_mgd / c.capacity_mgd < 0.8 AND w.cf_max < 1 THEN '1 room in plant, low regional stress'
         WHEN p.peak_mgd / c.capacity_mgd < 0.8 THEN '2 room in plant, stressed region'
         WHEN w.cf_max < 1 THEN '3 tight plant, low regional stress'
         ELSE '4 tight plant, stressed region'
       END AS screen,
       CASE
         WHEN COALESCE(c.capacity_mgd, 0) = 0 THEN
           'zero capacity listed: system likely buys all its water; ratio not meaningful'
         WHEN p.peak_mgd > 3 * c.capacity_mgd THEN
           'peak over 3x capacity: likely a units or data-entry error at the source'
         WHEN p.peak_mgd > c.capacity_mgd AND s.state = 'NJ' THEN
           'firm-capacity deficit (NJDEP reports this deficit too)'
         WHEN p.peak_mgd > c.capacity_mgd THEN
           'peak exceeds counted capacity: check wells or purchases outside the capacity figure'
         WHEN c.metric = 'source_capacity' THEN
           'pump capacity only (no treatment or firm figure): ratio understates how close to the limit'
         WHEN p.peak_mgd < 0.15 * c.capacity_mgd THEN 'very low use vs capacity: check units or idle plant'
         WHEN s.primary_source IN ('SWP', 'GWP') AND COALESCE(c.purchase_mgd, 0) = 0
              AND c.metric <> 'firm_capacity'  -- NJDEP firm capacity already counts purchase contracts
           THEN 'buys water but no contract amount loaded: capacity may understate supply'
       END AS check_flag
FROM systems s
JOIN system_capacity c ON c.pwsid = s.pwsid
JOIN system_peak p ON p.pwsid = s.pwsid
LEFT JOIN county_stress w ON w.fips = s.county_fips
LEFT JOIN (
    SELECT pwsid,
           MAX(CASE WHEN metric = 'allocation_monthly' THEN value_mgd END) AS allocation_monthly_mgd,
           MAX(CASE WHEN metric = 'allocation_annual' THEN value_mgd END) AS allocation_annual_mgd
    FROM capacity_obs
    WHERE metric IN ('allocation_monthly', 'allocation_annual')
    GROUP BY pwsid
) a ON a.pwsid = s.pwsid;
