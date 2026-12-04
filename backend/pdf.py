"""Create a PDF from an approved model result."""
from io import BytesIO
from xml.sax.saxutils import escape

from fastapi.responses import Response


def valuation_pdf(subject, result):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    stream = BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#153e32")
    title = "EstateIQ historical valuation"
    document = SimpleDocTemplate(stream, title=title, author="EstateIQ", leftMargin=.7 * inch, rightMargin=.7 * inch)
    usd = lambda number: f"${number:,.0f}"
    rows = [
        ["Valuation date", result["valuation_date"]],
        ["Estimated market value", usd(result["estimated_value"])],
        ["Prediction interval", f"{usd(result['lower'])} to {usd(result['upper'])}"],
        ["Held-out interval coverage", f"{result['observed_coverage']:.1%}"],
        ["Estimated value per square foot", usd(result["price_per_sqft"])],
        ["Building area / lot area", f"{subject.living_area:,} / {subject.lot_area:,} sq ft"],
        ["Bedrooms / bathrooms", f"{subject.bedrooms} / {subject.bathrooms:g}"],
        ["Year built", str(subject.year_built)],
        ["Coordinates", f"{subject.latitude:g}, {subject.longitude:g}"],
        ["Model version", result["model_version"]],
    ]
    table = Table(rows, colWidths=[2.5 * inch, 4.0 * inch], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0,0), (-1,-1), [colors.HexColor("#edf3ec"), colors.white]),
        ("BOTTOMPADDING", (0,0), (-1,-1), 8), ("TOPPADDING", (0,0), (-1,-1), 8),
    ]))
    blocks = [
        Paragraph(title, styles["Title"]),
        Paragraph(escape(result["region"]["name"]) + " · One-family property", styles["Heading2"]),
        table, Spacer(1, .2 * inch), Paragraph("Model factors", styles["Heading2"]),
        Paragraph(escape(result["explanation"]), styles["BodyText"]),
    ]
    for factor in result["factors"]:
        blocks.append(Paragraph(f"{escape(factor['factor'])}: {usd(factor['difference_usd'])}", styles["BodyText"]))
    blocks.append(Paragraph("Comparable recorded sales", styles["Heading2"]))
    blocks.append(Paragraph(escape(result["comparable_method"]), styles["BodyText"]))
    for sale in result["comparable_sales"]:
        blocks.append(Paragraph(f"{sale['parcel_id']} · {sale['sale_date']} · {usd(sale['sale_price'])} · {sale['distance_km']} km", styles["BodyText"]))
    if not result["comparable_sales"]:
        blocks.append(Paragraph("No qualifying prior sales met the comparable criteria.", styles["BodyText"]))
    blocks += [
        Paragraph("Scope and data", styles["Heading2"]),
        Paragraph(escape(result["breakdown_status"]), styles["BodyText"]),
        Paragraph("This historical analytical estimate is for research purposes. It does not replace a certified appraisal.", styles["BodyText"]),
        Paragraph(escape(result["source_url"]), styles["BodyText"]),
    ]
    document.build(blocks)
    return Response(stream.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="estateiq-historical-valuation.pdf"',
    })




def regional_valuation_pdf(result):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    stream = BytesIO()
    styles = getSampleStyleSheet()
    title = "EstateIQ regional price indication"
    document = SimpleDocTemplate(stream, title=title, author="EstateIQ")
    lines = [
        result["region"]["name"],
        f"Regional typical home value: ${result['indicative_value']:,.0f}",
        f"Requested valuation date: {result['valuation_date']}",
        f"Market data through: {result['data_through']}",
        result["method"],
        result["evidence_quality"],
        result["message"],
        result["location_note"],
        result["source_url"],
    ]
    document.build([Paragraph(title, styles["Title"])] + [
        block for line in lines if line for block in (Paragraph(escape(line), styles["BodyText"]), Spacer(1, 12))
    ])
    return Response(stream.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="estateiq-regional-valuation.pdf"',
    })


def experimental_valuation_pdf(result):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    stream = BytesIO()
    styles = getSampleStyleSheet()
    title = "EstateIQ experimental house price prediction"
    document = SimpleDocTemplate(stream, title=title, author="EstateIQ")
    lines = [
        result["region"]["name"],
        f"Estimated price: ${result['estimated_value']:,.0f}",
        f"Exploratory range: ${result['lower']:,.0f} to ${result['upper']:,.0f}",
        f"Historical temporal holdout interval coverage: {result['observed_coverage']:.1%}",
        f"Estimated price per square foot: ${result['price_per_sqft']:,.2f}",
        f"Regional typical home value: ${result['regional_typical_home_value']['typical_home_value']:,.0f}",
        f"Valuation date: {result['valuation_date']}",
        f"Market data through: {result['data_through']}",
        result["method"], result["model_version"], result["interval_note"], result["message"], result["source_url"],
    ]
    document.build([Paragraph(title, styles["Title"])] + [
        block for line in lines for block in (Paragraph(escape(line), styles["BodyText"]), Spacer(1, 12))
    ])
    return Response(stream.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="estateiq-experimental-valuation.pdf"',
    })
