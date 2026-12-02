# Cook County historical valuation model

The deployed local model is `cook-historical-947cb00e71`, a histogram gradient boosting regressor. Estimates are available only for one-family properties within Cook County, Illinois, on historical dates from **May 2 through December 3, 2019**. The API also requires area, lot area, bedrooms, bathrooms, build year, and coordinates. It checks geographic containment, observed feature ranges, and at least 15 nearby training sales.

| Holdout metric | Result |
| --- | --- |
| Eligible holdout parcels | 1,261 |
| Model mean absolute error | $80,733 |
| Local median baseline mean absolute error | $104,113 |
| Comparable-sales baseline mean absolute error | $94,374 |
| Median absolute error | $50,566 |
| Root mean squared error | $139,766 |
| R squared | 0.780 |
| Mean absolute percentage error | 37.82% |
| Median signed percentage error | −10.20% |
| Observed coverage of the nominal 90% interval | 91.12% |

The Cook County Assessor archive identifies arm’s-length records and supplies property characteristics for the sale period. The source query sampled up to 180 rows per month in chronological order. Sparse months and market segments may be underrepresented. Cleaning excluded missing or implausible inputs and retained the earliest eligible record for each parcel and deed. The model uses an earlier training window followed by distinct validation, interval-calibration, and test windows. Validation selected the model and the untouched test window gated serving. Future prices, assessment estimates, and Zillow indices are excluded from model features.

The interval uses split conformal absolute log residuals from the calibration period. Coverage is an empirical holdout result and may vary by segment. A high percentage error and the negative median signed error warrant caution. Geography may encode historic disparities even without protected-characteristic inputs. The report includes error metrics by available township and price segment. The UI explains feature sensitivity by replacing one feature at a time with its training median. These effects do not have a causal interpretation.

Recorded comparables predate the target date and are matched on distance, gross building area, and recency. Reported sale amounts are unadjusted. This historical model lacks support for current valuations, land/building market splits, tax determinations, or certified appraisals.

Source and reproducible metrics are available at [Cook County Open Data](https://datacatalog.cookcountyil.gov/d/5pge-nu6u) and in `reports/cook-model.json`.

