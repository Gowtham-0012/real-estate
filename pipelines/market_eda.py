"""Produce a regional housing market analysis from the normalized Zillow snapshot."""
from contextlib import closing
import csv
from datetime import date
from pathlib import Path
import sqlite3

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
SQL = """
WITH recent AS (
    SELECT r.region_id, r.name, r.state, r.level, MAX(o.month) AS latest_month
    FROM regions r JOIN observations o USING(region_id)
    GROUP BY r.region_id
)
SELECT recent.name, recent.state, recent.level, latest_month,
       current.typical_home_value AS typical_home_value,
       ROUND(100 * (current.typical_home_value / previous.typical_home_value - 1), 2) AS year_change_pct
FROM recent
JOIN observations current ON current.region_id = recent.region_id AND current.month = latest_month
LEFT JOIN observations previous ON previous.region_id = recent.region_id
    AND previous.month = date(latest_month, 'start of month', '-11 months', '-1 day')
ORDER BY recent.level, recent.state, recent.name
"""


def main():
    report_dir = ROOT / "reports"
    database = (ROOT / "data/processed/market.sqlite3").as_uri()
    with closing(sqlite3.connect(database + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        snapshot = connection.execute(SQL).fetchall()
        trends = connection.execute("""
            SELECT month, typical_home_value FROM observations
            JOIN regions USING(region_id) WHERE level = 'country' ORDER BY month
        """).fetchall()
    if not snapshot or not trends:
        raise ValueError("The market database must contain regional and US observations")
    with (report_dir / "market-snapshot.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(snapshot[0].keys())
        writer.writerows(snapshot)
    states = [row for row in snapshot if row["level"] == "state"]
    latest_month = max(row["latest_month"] for row in states)
    top = sorted(
        (row for row in states if row["latest_month"] == latest_month),
        key=lambda row: row["typical_home_value"],
    )[-10:]
    figure, axes = plt.subplots(2, 1, figsize=(10, 9), layout="constrained")
    dates = [date.fromisoformat(row["month"]) for row in trends]
    axes[0].plot(dates, [row["typical_home_value"] for row in trends], color="#087f5b", linewidth=2)
    axes[0].set(title="United States typical home value", ylabel="USD")
    axes[1].barh([row["name"] for row in top], [row["typical_home_value"] for row in top], color="#183153")
    axes[1].set(title=f"Highest state-level ZHVI values, {latest_month}", xlabel="USD")
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
    figure.suptitle("EstateIQ market analysis | Zillow Research ZHVI")
    figure.savefig(report_dir / "market-analysis.png", dpi=150)
    plt.close(figure)
    print(f"Analyzed {len(snapshot):,} regions and {len(trends):,} national monthly observations.")


if __name__ == "__main__":
    main()

