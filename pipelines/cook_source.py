"""Download bounded annual samples of the Cook County Assessor's qualified sales."""
import argparse
import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

SOURCE = "https://datacatalog.cookcountyil.gov/resource/5pge-nu6u.csv"
COLUMNS = (
    "pin", "class", "bldg_sf", "hd_sf", "beds", "fbath", "hbath", "age", "centroid_x",
    "centroid_y", "sale_date", "sale_price", "town_code", "nbhd", "doc_no", "pure_market_filter", "multi_ind",
)


def download(output, start, end, monthly_limit):
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    count = 0
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / output.name
        with staged.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS)
            writer.writeheader()
            for year in range(start, end + 1):
                criteria = f"class in ('202','203','204','205','206','207','208','209') and pure_market_filter='1' and multi_ind='0' and sale_year='{year}'"
                for month in range(1, 13):
                    query = urlencode({
                        "$select": ",".join(COLUMNS), "$where": criteria + f" and sale_month_of_year='{month}'",
                        "$order": "sale_date, :id", "$limit": monthly_limit,
                    })
                    for attempt in range(3):
                        try:
                            with urlopen(f"{SOURCE}?{query}", timeout=20) as response:
                                data = response.read().decode("utf-8-sig")
                            break
                        except (TimeoutError, URLError):
                            if attempt == 2:
                                raise
                            time.sleep(attempt + 1)
                    rows = csv.DictReader(StringIO(data))
                    if set(rows.fieldnames or []) != set(COLUMNS):
                        raise ValueError(f"{year}-{month:02}: invalid Cook County sales schema")
                    for row in rows:
                        writer.writerow(row)
                        count += 1
                print(f"Through {year}: {count:,} sales", flush=True)
        if not count:
            raise ValueError("The historic sample contains no sales.")
        staged.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=int, default=2015)
    parser.add_argument("--end", type=int, default=2019)
    parser.add_argument("--monthly-limit", type=int, default=300)
    args = parser.parse_args()
    if not 2013 <= args.start <= args.end <= 2023 or not 1 <= args.monthly_limit <= 2500:
        parser.error("Invalid year range or monthly limit")
    download(args.output, args.start, args.end, args.monthly_limit)

