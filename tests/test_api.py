"""Exercise the API against the real read-only datasets and an isolated account store."""
from datetime import date
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.experimental import ARTIFACT
from backend.main import api
from backend.properties import CATALOG, SALES
from backend.valuation import MODEL, REPORT

ROOT = Path(__file__).resolve().parents[1]


class SiteIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        environment = patch.dict(os.environ, {
            "ESTATEIQ_APP_DB": str(Path(self.temp.name) / "account-test.sqlite3"),
            "ESTATEIQ_JWT_SECRET": "isolated-integration-test-key-only!",
            "ESTATEIQ_DATABASE_URL": "",
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.client = TestClient(api)
        self.addCleanup(self.client.close)

    def test_market_coverage_local_filters_and_fallback(self):
        base = "/api/v1"
        coverage = self.client.get(base + "/coverage").json()
        self.assertEqual(len(coverage), 51)
        self.assertEqual(self.client.get(base + "/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get(base + "/market-trends").json()["region"]["name"], "United States")
        state = self.client.get(base + "/market-trends/NJ").json()
        self.assertEqual(state["region"]["state"], "NJ")
        self.assertGreater(len(state["history"]), 300)
        query = self.client.get(base + "/regions", params={"state": "NJ", "level": "zip", "q": "08701"}).json()
        self.assertEqual(query["items"][0]["zip"], "08701")
        estimate = self.client.post(base + "/valuations", json={
            "region_id": query["items"][0]["region_id"], "property_type": "single_family",
            "bedrooms": 3, "bathrooms": 2, "living_area": 1500,
        })
        self.assertEqual(estimate.json()["status"], "insufficient_data")
        self.assertGreater(estimate.json()["regional_typical_home_value"]["typical_home_value"], 0)
        self.assertEqual(self.client.get(base + "/jurisdictions/NJ/34029").json()["verification_status"], "Rule not verified")
        self.assertEqual(self.client.get(base + "/regions?state=nj").status_code, 422)
        self.assertEqual(self.client.get(base + "/market-trends/XX").status_code, 404)

    def test_current_regional_indications_for_all_states(self):
        base = "/api/v1"
        states = self.client.get(base + "/states").json()
        self.assertEqual(len(states), 51)
        subject = {"mode": "current", "property_type": "single_family", "bedrooms": 3,
                   "bathrooms": 2, "living_area": 1750}
        for state in states:
            with self.subTest(state=state["state"]):
                response = self.client.post(base + "/valuations", json={
                    **subject, "region_id": state["region_id"],
                })
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual(result["status"], "indicative")
                self.assertEqual(result["tier"], 3)
                self.assertEqual(result["region"]["state"], state["state"])
                self.assertEqual(result["valuation_date"], date.today().isoformat())
                self.assertLessEqual(result["data_through"], result["valuation_date"])
                self.assertGreater(result["indicative_value"], 0)
                self.assertIsNone(result["lower"])
                self.assertIsNone(result["upper"])
                self.assertEqual(result["comparable_sales"], [])

    def test_current_zip_pdf_and_validation(self):
        base = "/api/v1"
        region = self.client.get(base + "/market-trends/IL").json()["region"]
        subject = {"mode": "current", "region_id": region["region_id"], "property_type": "single_family",
                   "bedrooms": 3, "bathrooms": 2, "living_area": 1750, "zip_code": "60614"}
        response = self.client.post(base + "/valuations", json=subject)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "indicative")
        self.assertEqual(response.json()["region"]["zip"], "60614")
        pdf = self.client.post(base + "/valuations/report", json=subject)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        changed = self.client.post(base + "/valuations", json={**subject, "living_area": 2400, "bedrooms": 4})
        self.assertEqual(changed.json()["indicative_value"], response.json()["indicative_value"])
        for override in ({"zip_code": "90210"}, {"living_area": 1}, {"bedrooms": -1},
                         {"zip_code": "abc"}, {"year_built": 1700, "valuation_date": "1699-01-01"},
                         {"valuation_date": "2099-01-01"}):
            with self.subTest(override=override):
                self.assertEqual(self.client.post(base + "/valuations", json={**subject, **override}).status_code, 422)
        unsupported = self.client.post(base + "/valuations", json={**subject, "property_type": "land", "living_area": 0})
        self.assertEqual(unsupported.json()["status"], "insufficient_data")
        missing = self.client.post(base + "/valuations", json={**subject, "valuation_date": "1900-01-01"})
        self.assertEqual(missing.json()["status"], "insufficient_data")

    @unittest.skipUnless(ARTIFACT.is_file(), "Local pooled experimental model unavailable")
    def test_experimental_custom_inputs_and_support_limits(self):
        base = "/api/v1"
        state = self.client.get(base + "/market-trends/IL").json()["region"]["region_id"]
        subject = {"mode": "experimental", "region_id": state, "zip_code": "60614",
                   "property_type": "single_family", "living_area": 1600, "bedrooms": 3,
                   "bathrooms": 2, "lot_area": 5000, "year_built": 1985}
        result = self.client.post(base + "/valuations", json=subject).json()
        self.assertEqual(result["status"], "experimental")
        self.assertEqual(result["region"]["name"], "Cook County")
        self.assertFalse(result["geographic_extrapolation"])
        self.assertLess(result["lower"], result["estimated_value"])
        self.assertGreater(result["upper"], result["estimated_value"])
        for change in ({"living_area": 2400}, {"bedrooms": 4}, {"bathrooms": 3}):
            changed = self.client.post(base + "/valuations", json={**subject, **change}).json()
            self.assertEqual(changed["status"], "experimental")
            self.assertNotEqual(changed["estimated_value"], result["estimated_value"])
        alaska = self.client.get(base + "/market-trends/AK").json()["region"]["region_id"]
        outside = self.client.post(base + "/valuations", json={
            **subject, "region_id": alaska, "zip_code": "99501",
        }).json()
        self.assertEqual(outside["status"], "experimental")
        self.assertTrue(outside["geographic_extrapolation"])
        self.assertFalse(outside["training_state"])
        for change in ({"living_area": 40000}, {"property_type": "condo"}, {"lot_area": None}):
            rejected = self.client.post(base + "/valuations", json={**subject, **change}).json()
            self.assertEqual(rejected["status"], "insufficient_data")
        pdf = self.client.post(base + "/valuations/report", json=subject)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-"))

    @unittest.skipUnless(SALES.is_file(), "NYC processed snapshot unavailable")
    def test_historical_search_details_and_comparison(self):
        root = "/api/v1"
        rows = self.client.get(root + "/properties/search", params={"state": "NY", "limit": 2}).json()
        self.assertIsNotNone(rows["next_offset"])
        first, second = rows["items"]
        detail = self.client.get(root + "/properties/" + first["id"]).json()
        self.assertEqual(detail["sale"]["qualification"], "arm_length_unverified")
        self.assertIn(first["id"], [item["id"] for item in detail["history"]])
        comp = self.client.post(root + "/properties/compare", json={"ids": [second["id"], first["id"]]}).json()
        self.assertEqual([item["id"] for item in comp["items"]], [second["id"], first["id"]])
        self.assertEqual(self.client.get(root + "/properties/search?state=HI").json()["items"], [])
        self.assertEqual(self.client.get(root + "/properties/search?min_price=2&max_price=1").status_code, 422)
        self.assertEqual(self.client.get(root + "/comparables/" + first["id"]).status_code, 200)

    def test_authentication_bookmark_isolation_and_session_revocation(self):
        root = "/api/v1"
        self.assertEqual(self.client.get(root + "/saved-properties").status_code, 401)
        body = {"email": "visitor@example.test", "password": "unrelated test password"}
        self.assertEqual(self.client.post(root + "/auth/register", json=body).status_code, 201)
        self.assertEqual(self.client.post(root + "/auth/register", json=body).status_code, 409)
        token = self.client.cookies.get("estateiq_session")
        item_id = self.client.get(root + "/market-trends/NY").json()["region"]["region_id"]
        item = {"kind": "market", "item_id": item_id}
        self.assertEqual(self.client.post(root + "/saved-properties", json=item).status_code, 201)
        self.assertEqual(self.client.get(root + "/saved-properties").json()["items"], [item])
        self.assertEqual(self.client.get(root + "/admin/status").status_code, 403)
        self.assertEqual(self.client.post(root + "/auth/logout").status_code, 204)
        self.assertEqual(self.client.get(root + "/auth/me", headers={"Cookie": f"estateiq_session={token}"}).status_code, 401)
        self.assertEqual(self.client.post(root + "/auth/login", json=body).status_code, 200)
        self.assertEqual(self.client.delete(root + f"/saved-properties/market/{item_id}").status_code, 204)


    @unittest.skipUnless(MODEL.is_file() and REPORT.is_file(), "Local qualified model artifact unavailable")
    def test_historical_model_interval_explanation_comparables_and_pdf(self):
        # This subject appears in the source holdout; it is excluded from fitting and calibration.
        subject = {
            "region_id": "county:139", "property_type": "single_family", "bedrooms": 3,
            "bathrooms": 1, "living_area": 1368, "lot_area": 3780, "year_built": 1942,
            "valuation_date": "2019-07-02", "latitude": 41.9442119117404, "longitude": -87.7759389854741,
        }
        response = self.client.post("/api/v1/valuations", json=subject)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "estimated")
        self.assertLess(result["lower"], result["estimated_value"])
        self.assertGreater(result["upper"], result["estimated_value"])
        self.assertEqual(len(result["factors"]), 7)
        self.assertGreater(len(result["comparable_sales"]), 0)
        self.assertTrue(all(record["sale_date"] < subject["valuation_date"] for record in result["comparable_sales"]))
        pdf = self.client.post("/api/v1/valuations/report", json=subject)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        future = self.client.post("/api/v1/valuations", json={**subject, "valuation_date": "2026-01-01"}).json()
        self.assertEqual(future["status"], "insufficient_data")

    @unittest.skipUnless(CATALOG.is_file(), "Local property catalog unavailable")
    def test_multi_state_sales_and_assessment_rules(self):
        il = self.client.get("/api/v1/properties/search", params={"state": "IL", "min_bedrooms": 3, "limit": 1})
        first = il.json()["items"][0]
        self.assertGreaterEqual(first["bedrooms"], 3)
        self.assertEqual(first["qualification"], "assessor_qualified")
        self.assertEqual(self.client.get("/api/v1/properties/" + first["id"] + "/nearby-parcels").json()["status"],
                         "spatial_database_unconfigured")
        ct = self.client.get("/api/v1/properties/search", params={"state": "CT", "limit": 1}).json()["items"][0]
        self.assertEqual(ct["state"], "CT")
        self.assertIsNone(ct["county_fips"])
        rule = self.client.get("/api/v1/jurisdictions/NY/36061", params={
            "fiscal_year": "2025/2026", "property_class": "1", "taxable_assessed": "100000",
        }).json()
        self.assertEqual(rule["tax_estimate"], 19843)
        missing = self.client.get("/api/v1/jurisdictions/NY/36061", params={"fiscal_year": "2023/2024"}).json()
        self.assertEqual(missing["verification_status"], "Rule not verified")

    def test_state_boundary_coverage_matches_api(self):
        boundaries = json.loads((ROOT / "frontend/public/states.geojson").read_text())
        states = {feature["properties"]["state"] for feature in boundaries["features"]}
        coverage = self.client.get("/api/v1/coverage").json()
        self.assertEqual(states, {item["state"] for item in coverage})

