# EstateIQ project status

Last updated December 4, 2026.

## Academic experimental house price model

The current project objective is an academic house-price prediction prototype. The existing website defaults to the experimental model for custom single-family inputs. The regional indication and archived Cook County estimate remain selectable. Experimental output uses county-level market features; a selected ZIP or city resolves the county in the Zillow catalog. It requires building area, bedrooms, bathrooms, lot area and year built, with no parcel ID or coordinates.

- Prepared 16,395 usable unique property records from archived and recent Cook County (8,143 and 223), NYC (5,591), Philadelphia (1,627), and DC (811). All 5,053 Connecticut catalog single-family records with no reported non-use code lack building area, lot area, year built and room counts and were excluded. NYC rows lack bedroom and bathroom counts and retain them as missing. The model serves single-family inputs only. DC's residential extract does not consistently distinguish one-unit houses from other residential improvements. Building area definitions vary by source.
- Kept the earliest eligible sale per parcel. Reused the archive's arm's-length and single-parcel filters, kept qualified DC rows, and excluded observed repeated deeds, repeated recent Cook sale parcels and ambiguous or multi-card Cook improvement joins. Philadelphia, NYC and recent Cook sale qualification remains unverified. Philadelphia assessment dates and DC and NYC structural extracts cannot establish all features as of sale; prior-year Cook structures can miss subsequent changes. Historical market features use only observations dated before the sale month, but Zillow's currently revised snapshot may contain information unavailable at the historical prediction date.
- The pipeline compares direct log-price and log-price-to-regional-value targets with Random Forest and HistGradientBoosting. It weighs geographies equally within each model fit. Selection combines validation median APE and leave-one-state-out validation median APE. The selected Random Forest ratio model was refit on 13,484 records through September 2, 2026, calibrated on 1,217 later sales, and evaluated on 1,694 sales from September 24 through November 23, 2026. The numeric evidence and windows are in [pooled-experimental.json](reports/pooled-experimental.json).
- The temporal holdout returned MAE $291,789, RMSE $548,984, R squared 0.569, median APE 23.96%, and 90.38% empirical coverage for the 90% exploratory range. County ZHVI alone returned MAE $429,255 and median APE 35.31%. Leave-one-state-out geographic tests reported median APE of 32.14% for DC, 30.44% for Illinois, 25.06% for New York, and 36.91% for Pennsylvania. Range coverage varied from 72.15% to 95.50% across those holdouts.
- A December 4, 2026 API probe tried the ten highest-ranked county series in each state and DC, stopping on the first supported county, using the same 1,600 sq ft, three-bedroom, two-bathroom, 5,000 sq ft lot, 1985 single-family input. At least one county in each jurisdiction returned an estimate using October 2026 market data. All current requests in the probe extrapolate beyond the temporal evaluation window. Markets outside the sampled counties are marked geographically extrapolated. Requests such as Philadelphia ZIP 19148 or Austin ZIP 78704 were rejected for market features outside the fitted ranges. Probe results do not validate accuracy in any unobserved market.
- Same ZIP checks showed Cook 60614 at $342,439 for 1,600 sq ft and $581,088 for 2,400 sq ft with other inputs fixed. At 1,600 sq ft, independently changing to four bedrooms, three bathrooms or a 10,000 sq ft lot gave $337,740, $436,768 and $353,137. These effects reflect model associations. Price changes are not guaranteed monotonic. In Queens ZIP 11375 the area-only change produced $721,818 to $1,230,533. In Anchorage ZIP 99501 it produced $517,442 to $693,812 and was flagged as a geographic extrapolation.

Reproduce the local artifact with `python -B -m pipelines.train_experimental` from the project virtual environment. No new source download, database migration or deployment configuration was used.

## Earlier nationwide property-level model data audit

A validated current individual model remains unavailable in all 51 jurisdictions. The training blocker is access to geographically broad, verified closed-sale amounts and sale qualification joined to point-in-time structural features. The current model development effort excludes advertised prices, imputed transaction amounts, appraisal values, and the regional index as transaction labels.

- **Washington, DC.** Collected 1,000 official CAMA records with sale dates from August 24 through November 23, 2026. The assessor marked 828 as qualified. Address points gave an unambiguous ZIP for 970 of 999 distinct parcels. After screening duplicate parcel and sale-date pairs and joining structural fields and strictly earlier-month Zillow observations, 813 rows across 19 ZIPs remained. These are a short-window audit cohort. The public structural extract does not establish each field's as-of date at sale. The Zillow values use the revised local snapshot rather than archived release vintages.
- **Philadelphia, PA.** Collected 2,000 distinct single-family parcels with reported sale dates from July 30 through October 13, 2026. Of these, 1,686 had positive populated ZIP, lot area, living area, bedrooms, bathrooms and construction-year fields. The OPA extract did not supply an arm's-length flag. An assessment date is not proof of when each structural field applied.
- **Nationwide leads.** ICPSR ZTRAX requires restricted-data access and limits permitted use. RealEstateDataset has a nationwide latest-sale snapshot under a noncommercial license, with sales through June 3, 2026, but omits sale qualification and dated structural history. An authorized recorder-deed plus assessor panel, supplemented by licensed closed MLS prices where the public record lacks amounts, is the missing input. Coverage must be inspected by geography and verified-price provenance before training.

No nationwide model was trained or integrated from these extracts. MAE, RMSE, median absolute percentage error, interval coverage, and same-ZIP prediction sensitivity remain unmeasured for the proposed model. See the [source inventory](reports/DATA_SOURCES.md).

## Nationwide valuation upgrade

### Regional indication and website

- Verified the live localhost API on December 4, 2026 for all 50 states and DC. Every state-level single-family request returned Tier 3, with October 31, 2026 as the latest market observation. No jurisdiction currently has a validated individual current-date estimate. Cook County retains its validated historical estimate.
- The existing valuation form defaults to a current regional indication and resolves the selected market or ZIP in the Zillow catalog. County, city, ZIP and state matches use regional evidence. Individual ranges, per-square-foot prices, and comparable sales require property-level evidence. The original API mode and historical PDF remain supported.
- Tested state overview coverage in AL, AK, AZ, AR, CA, CO, CT, DE, DC, FL, GA, HI, ID, IL, IN, IA, KS, KY, LA, ME, MD, MA, MI, MN, MS, MO, MT, NE, NV, NH, NJ, NM, NY, NC, ND, OH, OK, OR, PA, RI, SC, SD, TN, TX, UT, VT, VA, WA, WV, WI and WY.
- Verified live custom single-family requests with 1,750 square feet, three bedrooms, two bathrooms, a 4,500 square foot lot and 1995 construction. ZIP-level results were CA 90210 $5,375,747, TX 78704 $718,254, FL 33133 $1,408,173, NY 11215 $1,573,126, IL 60614 $683,755, AK 99501 $355,232, HI 96816 $1,308,016 and DC 20002 $604,701. The dollar amounts are combined single-family and condo benchmarks for each ZIP.
- Ten API and pipeline tests passed. The production build and desktop and mobile Chrome smoke tests passed. Tests exercise missing optional details, unsupported property types, regional invariance to property features, invalid input, ZIP matching, historical regression and PDF output.

### Index adjustment experiment

A retrospective Cook County check used the existing model and the 1,261 sales in its May to December 2019 holdout. The adjustment froze the model date at May 2, 2019, then multiplied each prediction by the ratio of the prior month Cook County Zillow index to the April 2019 index. The historical index values come from the existing revised snapshot, so this is a retrospective test rather than a reconstruction of the values available on each sale date.

| Method | MAE | RMSE | Median absolute percentage error | Inherited interval coverage |
| --- | ---: | ---: | ---: | ---: |
| Existing historical model | $80,733.34 | $139,766.45 | 23.38% | 91.12% |
| Fixed model date | $80,733.34 | $139,766.45 | 23.38% | 91.12% |
| Fixed date with index adjustment | $80,823.33 | $139,951.53 | 23.44% | 91.20% |

The adjustment slightly increased each point error metric. Production still requires recent independently qualified sales and a geographic holdout before any current-date individual model or adjustment can be enabled.

### Recent property-level data

- Collected 2,500 Cook County single-family-class sales records across 2,480 parcel IDs, with recorded sale dates from September 2 through October 29, 2026. The sample is a bounded staging extract. The county flags a reporting lag and potential non-arm's-length sales. See [the data source inventory](reports/DATA_SOURCES.md).
- Retrieved 248 prior-year structural records for 247 of 248 sampled sale PINs. One matched PIN has multiple rows. Qualification, duplicate resolution and temporal/geographic validation remain pending.
- Illinois, New York and Connecticut remain the local catalog's property-level coverage. Every other jurisdiction uses the regional benchmark. Florida's assessment and sale rolls are documented as a candidate source. Multi-state point-in-time feature joins, address-level geocoding and a nationwide model with geographic and temporal holdouts remain open.

## Completed

- Preserved the original Zillow files, existing 813 MB market database, and market reports. The backend reads the original staging database in read-only mode. Six saved snapshots cover 17,934,777 monthly observations and 79,814 regions, across all 50 states and DC.
- Built the FastAPI market, historical sale, valuation, PDF, jurisdiction, coverage, account, admin, and optional spatial endpoints. Added a mobile-responsive React/Vite/Tailwind website, Leaflet maps, live trend charts, sale comparison, and saved records.
- Cleaned 32,986 NYC sales. Limited BBL linkage to 60 parcels returned 32 PLUTO coordinate/feature rows and 59 assessment rows. The derived catalog also includes 9,994 Connecticut transactions and 8,460 Cook County transactions. Raw sources are preserved.
- Trained five genuine Cook County candidate models against two baselines with separate chronological validation, calibration, and holdout windows. The passing historical model includes a calibrated interval, feature explanations, and comparable records. See `reports/cook-model.json` and `reports/MODEL_CARD.md`.
- Prepared Compose, an optional PostGIS account and parcel database, and AWS instructions. No cloud resources were provisioned.

## Pending and blockers

- The Cook County model is bounded to May–December 2019. Current property-level valuation requires recent qualified closed sales with point-in-time features and a fresh held-out evaluation. NYC sales currently lack an arm’s-length flag, and one upstream PLUTO batch returned HTTP 503. Connecticut OPM has non-use codes but lacks a pre-sale structural-feature/parcel join in the collected extract.
- Property-level catalog coverage is partial in NY, CT, and IL. Market-level ZHVI remains available nationwide.
- Land/building market splits lack independent vacant-land and local replacement-cost evidence. NYC separately reports source-assessed values, and the implemented NYC tax schedule is limited to the explicit class and fiscal year documented in the API.
- Code Integrity events 3077 and 3033 show Windows Enterprise signing policy blocking the installed pandas extension on Python 3.14 and also on the tested Python 3.12 environment. The website and model use SQLite, NumPy and scikit-learn and run under Python 3.12 without disabling security. Native Rollup was also blocked, so the build uses its official WASM package.
- Docker, psql, and WSL were unavailable on this machine. PostgreSQL/PostGIS queries and Compose still require a smoke test on a configured host. Repeated account attempts use an in-process development limiter. Add a shared production rate limit at the ingress for multi-worker hosting.

## Test results

- Eight API and pipeline tests passed. Desktop and mobile Chrome smoke tests passed market search, maps, three-state sales API integration, comparison, accounts, saved records, the Cook County historical estimate and PDF download, and fallback for unsupported regions. The Vite production build and Python dependency check passed.
- Reproduction commands are in the README. No test run applies a source migration to the original Zillow staging database.

## Exact next action

Run `docker compose --profile local-db up -d --build` on a Docker-enabled host after configuring `.env` and inspect the health endpoint. Then run `docker compose exec api python -m backend.spatial` with `ESTATEIQ_DATABASE_URL` configured and check `GET /api/v1/properties/{property_id}/nearby-parcels` with a catalog record that has coordinates. For the next data milestone, acquire recent reassessments and arm’s-length sales from the Cook County Assessor and verify point-in-time feature joins before training a current-date model.


