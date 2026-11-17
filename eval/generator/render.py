"""Render a GeneratedInvoice to HTML with one of the layouts in templates/."""

import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from eval.generator.invoice import GeneratedInvoice

TEMPLATES_DIR = Path(__file__).parent / "templates"
LAYOUTS = ("classic", "modern", "compact")  # synthetic-v1; must keep rendering byte-identically


def indian_grouping(amount: Decimal) -> str:
    """1234567.5 -> '12,34,567.50' (lakh/crore grouping)."""
    sign = "-" if amount < 0 else ""
    whole, frac = f"{abs(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join([*groups, tail]) + "." + frac


def western_grouping(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def plain(amount: Decimal) -> str:
    return f"{amount:.2f}"


# Each layout differs in how it writes dates and money, so OCR and models see variety.
LAYOUT_FORMATS = {
    "classic": {"date": "%d/%m/%Y", "money": indian_grouping, "currency": "₹"},
    "modern": {"date": "%d-%m-%Y", "money": plain, "currency": "Rs."},
    "compact": {"date": "%d %b %Y", "money": western_grouping, "currency": "INR"},
    # Bordered tables in varied styles, for testing OCR on borders we didn't tune on.
    # Its date format comes from the per-document style.
    "bordered": {"date": None, "money": indian_grouping, "currency": "₹"},
}


def bordered_style(rng: random.Random) -> dict:
    """Random table styling for the `bordered` layout: line weight, colour, pattern, shading."""
    return {
        "width": rng.choice([1, 2, 3, 4]),
        "color": rng.choice(["#000", "#333", "#666", "#999"]),
        "line": rng.choice(["solid", "solid", "dotted", "double"]),
        "rules": rng.choice(["grid", "grid", "horizontal"]),
        "header_bg": rng.choice(["#fff", "#eee", "#ddd", "#bbb"]),
        "font_pt": rng.choice([8.5, 9.5, 10.5]),
        "date": rng.choice(["%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"]),
    }


_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=True,
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


def render_html(inv: GeneratedInvoice, layout: str, style: dict | None = None) -> str:
    fmt = LAYOUT_FORMATS[layout]
    date_format = style["date"] if style else fmt["date"]

    def money(value: Decimal) -> str:
        return fmt["money"](value)

    def fdate(value: date) -> str:
        return value.strftime(date_format)

    return _env.get_template(f"{layout}.html.j2").render(
        inv=inv,
        t=inv.truth,
        money=money,
        fdate=fdate,
        currency=fmt["currency"],
        half_rate=inv.gst_rate / 2,
        style=style or {},
    )


def render_pdf(inv: GeneratedInvoice, layout: str, style: dict | None = None) -> bytes:
    # Imported lazily: WeasyPrint needs Pango, which only the generator image and CI have.
    from weasyprint import HTML

    # A fixed identifier and no creation date keep output byte-identical for the same input.
    return HTML(string=render_html(inv, layout, style), base_url=str(TEMPLATES_DIR)).write_pdf(
        pdf_identifier=b"hisaab-synthetic"
    )
