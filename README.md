# EstateIQ

EstateIQ is a real-data US housing market and property research website with historical model-based estimates for eligible Cook County properties.

## Run locally

Use two PowerShell terminals in the project root. The existing normalized data and trained artifact are ready to use.

**Terminal 1**

```powershell
if (-not (Test-Path .venv-app/Scripts/python.exe)) { py -3.12 -m venv .venv-app }
.\.venv-app\Scripts\python.exe -m pip install -r backend/requirements.txt
$env:ESTATEIQ_JWT_SECRET = .\.venv-app\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
$env:OMP_NUM_THREADS = '2'
.\.venv-app\Scripts\python.exe -B -m uvicorn backend.main:api --host 127.0.0.1 --port 8000
```

**Terminal 2**

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

Open [EstateIQ](http://127.0.0.1:4173) or [FastAPI Swagger](http://127.0.0.1:8000/docs). The Vite proxy makes both data and account sessions available on the UI origin. To keep sessions valid across server restarts, load the same secret from a private environment configuration. To grant admin to an existing account in the local database, run `.\.venv-app\Scripts\python.exe -B -m backend.promote_admin user@example.com`.

## Verify locally

```powershell
$env:OMP_NUM_THREADS = '2'
.\.venv-app\Scripts\python.exe -B -m unittest discover -s tests -v
$env:ESTATEIQ_BROWSER_PATH = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
node frontend/smoke.mjs
```

The browser test needs both servers running and creates a test account in the active app database. For isolation, set `ESTATEIQ_APP_DB` to a separate SQLite file before starting Uvicorn.

Windows Code Integrity blocked pandas native extensions on both installed Python versions. The Python 3.12 environment successfully ran the API and trained the model without pandas. Node 26 required the WebAssembly build of Rollup. The Windows policy remains in effect.

## Market data

Six local Zillow files were imported. The source headers span March 2000 to October 2026. The normalized staging database contains 17,934,777 monthly observations across 79,814 regions, and the coverage registry has market data for all 50 states and DC through October 2026.

| Table in data/processed/market.sqlite3 | Contents |
| --- | --- |
| sources | Source URL, original filename, SHA-256 checksum, effective month, and update frequency |
| regions | Zillow region ID and geographic level, display name, ZIP, source-reported geography, and supplied county FIPS |
| observations | One row per available region and month, with the regional typical home value in USD |
| coverage | Status and latest available state series month for all 50 states and DC |

The quality report at `data/processed/market-quality.json` includes the source columns, row counts, geographic coverage, and missing observations. Missing observations remain gaps. ZIP and FIPS are text fields. County names supplied for ZIPs, cities, and neighborhoods describe Zillow's source associations. Original Zillow download dates are unknown. Review usage terms before publishing the datasets.

The regional EDA outputs are `reports/market-snapshot.csv` and `reports/market-analysis.png`. The table compares each region's most recent observed value with its value in the same month a year earlier where both observations exist.

Sources are [Zillow Research housing data](https://www.zillow.com/research/data/), [ZHVI methodology](https://www.zillow.com/research/zhvi-methodology/), and [Census ANSI/FIPS geography codes](https://www.census.gov/library/reference/code-lists/ansi.html).

## Property transaction source

The NYC rolling sales report covers a 50,000-row API sample collected on December 2, 2026, across five NYC boroughs. Among records with valid parcel identifiers and sale dates, 16,725 had missing or nonpositive prices. Another 289 rows repeated a previously seen parcel, unit, date, and price key. The 32,986 unique positive-price keys are source records awaiting eligibility checks. The NYC feed lacks an explicit arm's-length flag, and gross square footage represents a different measurement from living area. Assessment linkage and point-in-time property feature checks remain pending.

Sources are [NYC Department of Finance rolling sales](https://www.nyc.gov/site/finance/property/property-rolling-sales-data.page) and [NYC Open Data feed](https://data.cityofnewyork.us/dataset/NYC-Citywide-Rolling-Calendar-Sales/usep-8jbt).

## Property catalog and valuation

The Home Valuation section defaults to **Experimental house price prediction**. Choose a county, city or ZIP in the Market Explorer, or select a state and enter a ZIP in the form. Supply a single-family home's building area, bedrooms, bathrooms, lot area and year built. The model uses county-level market features and flags geographic or temporal extrapolation. Inputs outside observed support are declined. See [experimental evaluation](reports/pooled-experimental.json) and [project status](PROJECT_STATUS.md) for coverage and limitations. Run `python -B -m pipelines.train_experimental` with the project's existing data and virtual environment to rebuild the artifact.

The website exposes historical records sourced from NYC, Connecticut, and Cook County. NYC assessment roll values and sold prices are labeled separately. The separate **Current regional indication** option returns a Zillow benchmark for single-family or condo inputs as of today's date. Select a state or local market in the Market Explorer, enter your own property details, and optionally enter a ZIP. The result identifies the market and observation month and can be downloaded as a PDF. Property adjustments, individual prediction ranges and comparable sales require a validated property-level model.

To try the validated historical valuation, choose **Illinois, then County, then Cook County**. Choose **Cook County historical estimate** in the valuation form. Use **2019-07-02**, 1,368 sq ft building area, 3,780 sq ft lot area, 3 bedrooms, 1 bathroom, year built 1942, latitude 41.9442119117404, and longitude -87.7759389854741. These inputs are from a held-out source record. The result includes an estimated price range, feature effects, earlier recorded sales, and a downloadable PDF.

Generated artifacts are listed in [the source registry](reports/DATA_SOURCES.md), [the model card](reports/MODEL_CARD.md), and [the implementation checklist](PROJECT_STATUS.md). [Docker and AWS instructions](reports/AWS_DEPLOYMENT.md) include the PostgreSQL/PostGIS option.

