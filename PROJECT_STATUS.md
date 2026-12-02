# EstateIQ project status

Last updated December 2, 2026.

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


