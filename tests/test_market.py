import csv
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from pipelines.market import MEASURE, build, value_as_price


class MarketImportTests(unittest.TestCase):
    def test_only_positive_finite_market_values_are_accepted(self):
        for invalid in ("", "NaN", "inf", "-1", "0", "unknown"):
            with self.subTest(invalid=invalid):
                self.assertIsNone(value_as_price(invalid))
        self.assertEqual(value_as_price("123456.78"), 123456.78)

    def test_market_import_preserves_geographic_codes_and_observed_months(self):
        with TemporaryDirectory() as temp:
            raw = Path(temp) / "raw"
            raw.mkdir()
            output = Path(temp) / "processed"
            path = raw / f"snapshot{MEASURE}.csv"
            header = [
                "RegionID", "RegionType", "RegionName", "SizeRank", "State",
                "StateCodeFIPS", "MunicipalCodeFIPS", "2024-01-31", "2024-02-29",
            ]
            rows = [
                ["1", "state", "New Jersey", "0", "", "", "", "400000", "410000"],
                ["2", "county", "Ocean County", "1", "NJ", "34", "029", "500000", ""],
                ["3", "zip", "08701", "2", "NJ", "", "", "", "600000"],
                ["3", "zip", "08701", "2", "NJ", "", "", "500000", "600000"],
                ["4", "zip", "8701", "3", "NJ", "", "", "500000", "600000"],
            ]
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(header)
                writer.writerows(rows)
            before = path.read_bytes()
            build(raw, output)
            database = sqlite3.connect(output / "market.sqlite3")
            try:
                self.assertEqual(database.execute("SELECT COUNT(*) FROM coverage").fetchone()[0], 51)
                self.assertEqual(database.execute("SELECT status FROM coverage WHERE state='NJ'").fetchone()[0], "Market data only")
                self.assertEqual(database.execute("SELECT county_fips FROM regions WHERE level='county'").fetchone()[0], "34029")
                self.assertEqual(database.execute("SELECT zip FROM regions WHERE level='zip'").fetchone()[0], "08701")
                self.assertEqual(database.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 4)
            finally:
                database.close()
            stats = json.loads((output / "market-quality.json").read_text(encoding="utf-8"))["files"][0]
            self.assertEqual(stats["duplicate_regions"], 1)
            self.assertEqual(stats["invalid_regions"], 1)
            self.assertEqual(stats["missing_cells"], 2)
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

