"""Builds one synthetic GST invoice: ground truth plus the extra details only the PDF shows."""

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from eval.generator.gstin import STATES, generate_gstin
from eval.generator.seeding import faker_from
from hisaab_schemas import InvoiceExtraction, LineItem

PAISE = Decimal("0.01")
RUPEE = Decimal("1")
ZERO = Decimal("0.00")

# Fixed financial year (2025-26) so dates never depend on when the generator runs.
FY_START = date(2025, 4, 1)
FY_DAYS = 365
FY_LABEL = "25-26"

GST_RATES = [Decimal(r) for r in ("5", "12", "18", "28")]

# (description, HSN/SAC, min rate, max rate) in rupees.
CATALOG: list[tuple[str, str, int, int]] = [
    ("Laptop computer", "8471", 35000, 90000),
    ("LED monitor 24 inch", "8528", 8000, 18000),
    ("Wireless keyboard and mouse set", "8471", 900, 3500),
    ("A4 copier paper (ream of 500)", "4802", 220, 380),
    ("Spiral notebooks (pack of 10)", "4820", 300, 650),
    ("Ballpoint pens (box of 50)", "9608", 250, 600),
    ("Office chair, mesh back", "9401", 4500, 12000),
    ("Steel filing cabinet", "9403", 7000, 16000),
    ("Printer toner cartridge", "8443", 2200, 6500),
    ("Cotton t-shirts (bulk)", "6109", 180, 450),
    ("Basmati rice, 25 kg bag", "1006", 1800, 3200),
    ("Packaged drinking water (case of 24)", "2201", 160, 320),
    ("Software maintenance services", "9983", 15000, 60000),
    ("Annual IT support contract", "9987", 20000, 80000),
    ("Goods transport charges", "9965", 2500, 15000),
    ("Consulting services", "9982", 10000, 75000),
]

COMPANY_SUFFIXES = [
    "Traders",
    "Enterprises",
    "Industries",
    "Pvt Ltd",
    "Agencies",
    "& Sons",
    "Solutions LLP",
    "Distributors",
]


@dataclass
class Party:
    name: str
    gstin: str
    address: str
    state: str


@dataclass
class GeneratedInvoice:
    truth: InvoiceExtraction
    seller: Party
    buyer: Party
    gst_rate: Decimal
    round_off: Decimal

    @property
    def intra_state(self) -> bool:
        return self.seller.gstin[:2] == self.buyer.gstin[:2]


def _party(rng: random.Random, fake, state_code: str) -> Party:
    name = f"{fake.last_name()} {rng.choice(COMPANY_SUFFIXES)}"
    street = fake.street_address().replace("\n", ", ")
    state = STATES[state_code]
    address = f"{street}, {fake.city()}, {state} {fake.postcode()}"
    return Party(name, generate_gstin(rng, state_code), address, state)


def _line_items(rng: random.Random) -> list[LineItem]:
    items = []
    for description, hsn, lo, hi in rng.sample(CATALOG, rng.randint(1, 10)):
        quantity = Decimal(rng.randint(1, 25))
        rate = (Decimal(rng.randint(lo * 100, hi * 100)) / 100).quantize(PAISE)
        items.append(
            LineItem(
                description=description,
                hsn_sac=hsn,
                quantity=quantity,
                rate=rate,
                taxable_value=(quantity * rate).quantize(PAISE),
            )
        )
    return items


def build_invoice(rng: random.Random) -> GeneratedInvoice:
    fake = faker_from(rng)

    seller_code = rng.choice(sorted(STATES))
    intra = rng.random() < 0.5
    buyer_code = seller_code if intra else rng.choice(sorted(set(STATES) - {seller_code}))
    seller = _party(rng, fake, seller_code)
    buyer = _party(rng, fake, buyer_code)

    items = _line_items(rng)
    taxable_total = sum((i.taxable_value for i in items), ZERO)
    gst_rate = rng.choice(GST_RATES)

    if intra:
        half = (taxable_total * gst_rate / 200).quantize(PAISE, ROUND_HALF_UP)
        cgst, sgst, igst = half, half, ZERO
    else:
        cgst, sgst = ZERO, ZERO
        igst = (taxable_total * gst_rate / 100).quantize(PAISE, ROUND_HALF_UP)

    exact_total = taxable_total + cgst + sgst + igst
    grand_total = exact_total.quantize(RUPEE, ROUND_HALF_UP).quantize(PAISE)

    number_style = rng.randrange(3)
    serial = rng.randint(1, 9999)
    invoice_number = [
        f"INV/{FY_LABEL}/{serial:04d}",
        f"GST-{serial + 1000}",
        f"{rng.choice('ABCDEFGH')}/{serial}/{FY_LABEL}",
    ][number_style]

    truth = InvoiceExtraction(
        invoice_number=invoice_number,
        invoice_date=FY_START + timedelta(days=rng.randrange(FY_DAYS)),
        seller_name=seller.name,
        seller_gstin=seller.gstin,
        buyer_name=buyer.name,
        buyer_gstin=buyer.gstin,
        taxable_total=taxable_total,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        grand_total=grand_total,
        line_items=items,
    )
    return GeneratedInvoice(truth, seller, buyer, gst_rate, grand_total - exact_total)
