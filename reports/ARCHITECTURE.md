# EstateIQ architecture

```mermaid
flowchart LR
    Browser[React and Leaflet] -->|Same-origin API requests| API[FastAPI]
    API -->|Read only| Zillow[(Zillow market SQLite)]
    API -->|Read only| Catalog[(Historical sale catalog)]
    API --> Model[Cook County model and PDF reports]
    API --> Accounts[(Account SQLite or PostgreSQL)]
    API --> Spatial[(Optional PostGIS parcel index)]
    NY[NYC sales, PLUTO, and assessment rolls] --> Catalog
    CT[Connecticut sales] --> Catalog
    IL[Qualified Cook County sales] --> Catalog
    IL --> Model
    Catalog -->|Operator sync| Spatial
```

| Store | Entity | Keys and relationships |
| --- | --- | --- |
| Market staging | Sources, regions, observations, coverage | Source filename links regions to snapshots. Observations use region ID and month. Coverage uses state postal code and FIPS. |
| Historical staging and catalog | NYC sale, BBL, and assessment; consolidated records | Source parcel IDs are text. The catalog exposes a deterministic source-specific record ID. Assessment year is separate from transaction date. |
| Accounts | Accounts, sessions, bookmarks | Sessions and bookmarks reference account ID. Bookmark kind selects market or sale. Bookmarks use compound uniqueness by account, kind, and record. |
| Optional PostGIS | Parcels | County FIPS plus source parcel ID. PostGIS geography points use SRID 4326 and a GiST index. |
| Model bundle | Fitted estimator, calibration radius, feature ranges, and eligible training sales | Bundle and evaluation report must agree on model version. Only a trusted local artifact should be loaded. |

