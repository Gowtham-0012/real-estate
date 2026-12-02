"""Verified NYC FY 2025/2026 rate schedule for published property tax classes."""
from decimal import Decimal, ROUND_HALF_UP

COUNTIES = {"36005", "36047", "36061", "36081", "36085"}
FISCAL_YEAR = "2025/2026"
RATES = {"1": Decimal(".19843"), "2": Decimal(".12439"), "3": Decimal(".11108"), "4": Decimal(".10848")}
SOURCE = "https://www.nyc.gov/site/finance/taxes/property-tax-rates.page"
METHOD = "https://www.nyc.gov/site/finance/taxes/calculating-your-property-taxes.page"


def rate_rule(state, county, fiscal_year, property_class, taxable_assessed):
    if state != "NY" or county not in COUNTIES or fiscal_year != FISCAL_YEAR or property_class not in RATES:
        return {"verification_status": "Rule not verified", "tax_estimate": None}
    rate = RATES[property_class]
    amount = None
    if taxable_assessed is not None:
        amount = float((taxable_assessed * rate).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))
    return {
        "verification_status": "Verified rate schedule", "authority": "NYC Department of Finance",
        "fiscal_year": FISCAL_YEAR, "property_class": property_class, "rate": float(rate),
        "tax_estimate": amount, "amount_type": "Estimated annual levy before abatements",
        "source_url": SOURCE, "method_url": METHOD,
    }

