# State sources

The full working tracker, with gather and refresh steps for each state, is the Sheet
"Water System Capacity Data: State-by-State Collection Methods" (https://claude.ai/artifact/HTmCGQce6k67Qb8y4cJTi8).
This file is a snapshot (December 2026) so the repo stands on its own.

Method codes: **A** bulk download · **B** per-system page scrape · **C** PDF extraction ·
**D** water use / supply-plan database · **E** public records request · **F** utility outreach

| State | Capacity | Peak demand | Methods | Cadence | Effort | Main source |
|---|---|---|---|---|---|---|
| AL | Permits/records | Records request | E | Annual | High | [ADEM](https://adem.alabama.gov/water/drinking-water-branch/information-consumers) |
| AK | Permits/records | Records request | E | Annual | Medium | [DEC DWW](https://dec.alaska.gov/eh/dw/drinking-water-watch-help/) |
| AZ | Permits/records | Annual volumes | D, E | Annual | Medium | [ADWR CWS dashboard](https://www.azwater.gov/node/3504) |
| AR | Check fields | Records request | B, E | Annual | Medium | [ADH system pages](https://www.ark.org/health/eng/autoupdates/details/485.htm) |
| **CA** | Published, bulk | Max day | A | Annual | Low | [eAR](https://www.waterboards.ca.gov/drinking_water/certlic/drinkingwater/ear.html) — **pilot** |
| CO | Permits/records | Records request | E | Annual | High | [CDPHE](https://cdphe.colorado.gov/dwinfo) |
| CT | PDF (supply plans) | Plans | C, E | Plan cycle | Medium | [WUCC plans](https://portal.ct.gov/DPH/Drinking-Water/WUCC/WUCC-Plans) |
| DE | PDF | Max-month | C, E | ~3 yrs | Medium | [DNREC WSCC](https://dnrec.delaware.gov/water/boards/water-supply-coordination) |
| DC | PDF | Plans | C, F | Annual | Low | Washington Aqueduct / DC Water |
| FL | Published, bulk (SFWMD layer) | Records request | A, E | Annual | Medium | [SFWMD plant layer](https://geoweb.sfwmd.gov/agsext2/rest/services/WaterSupplyPlanningImplementation/PWS_WTP/MapServer/0) |
| GA | Permits/records | Records request | B, E | Annual | High | [GA DWW](http://gadrinkingwater.net) |
| HI | Permits/records | Monthly volumes | D, E | Monthly | Medium | [CWRM](https://dlnr.hawaii.gov/cwrm/info/waterusereport/) |
| ID | Permits/records | Records request | E | Annual | High | [DEQ](https://www.deq.idaho.gov/water-quality/drinking-water/) |
| IL | Permits/records | Annual volumes | D, E | Annual | Medium | [ISWS IWIP](https://water-supply.isws.illinois.edu/resources/water-use-reporting/water-use-data/) |
| IN | Source capability, bulk | Monthly volumes | A, E | Annual | Low | [DNR SWWF](https://www.in.gov/dnr/water/water-availability-use-rights/significant-water-withdrawal-facility-data) |
| IA | Check fields | — | A | Annual | Low | [Iowa plants dataset](https://catalog.data.gov/dataset/water-treatment-plants) |
| KS | Permits/records | Monthly volumes | D, E | Annual | Medium | [KDA water use](https://agriculture.ks.gov/water-use-reporting) |
| KY | Published, per system | Annual | B, A | Annual | Medium | [WRIS](https://wris.ky.gov/Portal/SysData) |
| LA | Permits/records | Records request | B, E | Annual | High | [LDH grades](https://www.ldh.la.gov/page/4563) |
| ME | Permits/records | Records request | E, F | Annual | Medium | [Maine CDC](https://maine.gov/dhhs/mecdc/environmental-health/dwp/pws.shtml) |
| MD | Permits/records (CMPs, MORs) | Records request | E | Annual | High | [MDE](https://mde.maryland.gov/programs/water/water_supply/Pages/CapacityManagement.aspx) |
| MA | Permits/records | Annual (ASR) | D, E | Annual | Medium | [MassDEP ASR](https://www.mass.gov/how-to/public-water-supply-annual-statistical-reporting-via-edep) |
| MI | Permits/records | Annual volumes | A, E | Annual | Medium | [EGLE water use](https://www.michigan.gov/egle/about/organization/geologic-resources-management/water-use/reporting/water-use-data) |
| MN | PDF (supply plans) | Plans | C, D | 10-yr plans | Medium | [DNR plans](https://dnr.state.mn.us/waters/watermgmt_section/appropriations/eandc_plan.html) |
| MS | Permits/records | Records request | E | Annual | High | [MSDH](https://msdh.ms.gov/page/resources/7784.pdf) |
| MO | Check fields | Annual | A, D, E | Annual | Low | [DNR census](https://dnr.mo.gov/node/141061/) |
| MT | Permits/records | Records request | E | Annual | High | [LFD data project](https://static.legmt.gov/Divisions/LFD/Committees/MARA/GWE-MT-Water-Wastewater-Data-Project-Phase1-May2026.pdf) |
| NE | Permits/records | Records request | E | Annual | High | [DWEE DWW](https://dwee.nebraska.gov/node/1109) |
| NV | Permits/records | Annual (groundwater) | D, E | Annual | Medium | [NDWR](https://water.nv.gov/data/water-use-inventories) |
| NH | PDF | Records request | C, E | Annual | Medium | [NHDES directory](https://www.des.nh.gov/sites/g/files/ehbemt341/files/documents/2020-01/dwgb-13-2.pdf) |
| **NJ** | Firm capacity, per system | Peak-month avg day | B | Quarterly | Low | [NJDEP](https://www.nj.gov/dep/watersupply/pws.html) — **pilot** |
| NM | Permits/records | 5-yr reports | D, E | 5 yrs | High | [OSE](https://www.ose.state.nm.us/WUC/wuc_waterUseData.php) |
| **NY** | Source capacity in PDFs | Max day | A, B | Annual | Low | [DEC open data](https://catalog.data.gov/dataset/water-withdrawals-by-facility-beginning-2009) — **pilot** |
| **NC** | Permitted, per plant | Max day | B, D | Annual | Low | [LWSP](https://www.ncwater.org/wudc/app/lwsp/search.php) — **pilot** |
| ND | Permits/records | Records request | E | Annual | High | [DEQ](https://deq.nd.gov/MF/DWP) |
| OH | Permits/records (approved capacity; the linked PDF is 2010 design guidance, not a list) | Records request | E | Annual | High | [Ohio EPA](https://dam.assets.ohio.gov/image/upload/epa.ohio.gov/Portals/28/documents/engineering/ApprovedCapacity.pdf) |
| OK | Permits/records | Records request | E | Annual | High | [OWRB](https://www.oklahoma.gov/owrb/data-and-maps/interactive-maps.html) |
| OR | Check fields | Records request | A, B, E | Quarterly | Medium | [OHA Data Online](https://yourwater.oregon.gov/search.php) |
| PA | Permits/records | Daily (surface water) | A, E | Monthly | Medium | [DEP water reports](https://www.pa.gov/agencies/dep/data-and-tools/reports/water-reports.html) |
| RI | PDF (WSSMPs) | Plans | C, E | 5-yr plans | Medium | [WSSMP rules](https://rules.sos.ri.gov/regulations/Part/490-00-00-2) |
| SC | Permits/records | Annual volumes | D, E | Annual | Medium | [DES water use](https://des.sc.gov/programs/bureau-water/surface-water-withdrawals/surface-groundwater-annual-water-use-report) |
| SD | Permits/records | Records request | E | Annual | High | [DANR](https://danr.sd.gov/OfficeOfWater/DrinkingWater/) |
| TN | Restricted | Restricted | E, F | Annual | High | [USGS Circ. 1522](https://pubs.usgs.gov/publication/cir1522/full) |
| TX | Check fields | Monthly volumes | A, B, E | Annual | Medium | [TWDB](https://www3.twdb.texas.gov/apps/SARA/reports/list) |
| UT | Permits/records | Monthly volumes | D, E | Annual | Medium | [Water Rights](https://waterrights.utah.gov/distinfo/wuse.asp) |
| VT | Permits/records | Records request | E, F | Annual | Medium | [DWGWPD](https://dec.vermont.gov/water/contacts) |
| VA | Permits/records (permitted capacity) | Records request | E | Annual | High | [VDH](https://vdh.virginia.gov/drinking-water/?p=121) |
| WA | Approved connections, bulk | Records request | A, E | Annual | Low | [DOH downloads](https://doh.wa.gov/data-statistical-reports/environmental-health/drinking-water-system-data/data-download) |
| WV | Permits/records | Monthly volumes | D, E | Annual | Medium | [WVDEP](https://dep.wv.gov/WWE/wateruse) |
| WI | Rated capacity per treatment plant (MGD, W-20) and well yield (W-16) | Max day pumpage (W-14) | A, C | Annual | Low | [PSC](https://apps.psc.wi.gov/ARS/WEGSqueries/default.aspx) (fields confirmed in Madison's 2019 annual report) |
| WY | Permits/records | Records request | E | Annual | High | [EPA R8](https://www.epa.gov/node/15659) |

## Suggested order after the pilot

1. **Low-effort public data:** KY, IN, WA, FL, PA, WI, MO, IA (and confirm the "Check fields" states).
2. **PDF plans:** CT, MN, RI, NH, DE.
3. **Records requests**, starting with the paper's highest-risk states (CO, TX, NE) and major data center markets.
