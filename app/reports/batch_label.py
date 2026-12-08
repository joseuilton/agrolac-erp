"""Batch label (100 x 60 mm) with QR code of the batch code."""

from __future__ import annotations

import io

import qrcode
from fpdf import FPDF

from app.core import fmt, settings
from app.reports.base import GREEN, MUTED, TEXT, safe


def _qr_png(data: str) -> io.BytesIO:
    img = qrcode.make(data, box_size=6, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def batch_label_pdf(batch: int | dict) -> bytes:
    """Build the label. ``batch`` is a batch id or a dict with keys:
    code, product, unit, manufactured_on, expires_on, initial_qty (po_code optional)."""
    if not isinstance(batch, dict):
        from app.services import production_service

        batch = production_service.label_data(batch)
    try:
        company = settings.get_text("company.name", "Laticínio")
        city = settings.get_text("company.city", "Venturosa/PE")
    except Exception:
        company, city = "Laticínio", "Venturosa/PE"

    pdf = FPDF(orientation="L", unit="mm", format=(60, 100))
    pdf.set_auto_page_break(False)
    pdf.set_margins(4, 4, 4)
    pdf.add_page()

    pdf.set_text_color(*GREEN)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(62, 5, safe(company), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*MUTED)
    pdf.cell(62, 3.5, safe(city), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    pdf.set_text_color(*TEXT)
    pdf.set_font("Helvetica", "B", 12)
    pdf.multi_cell(62, 5.5, safe(batch.get("product", "")), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.5)

    rows = [
        ("Lote", batch.get("code", "")),
        ("Fabricação", fmt.date_br(batch.get("manufactured_on"))),
        ("Validade", fmt.date_br(batch.get("expires_on"))),
        ("Quantidade", fmt.qty(batch.get("initial_qty"), batch.get("unit"))),
    ]
    if batch.get("po_code"):
        rows.append(("OP", batch["po_code"]))
    for k, v in rows:
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(18, 4.6, safe(k))
        pdf.set_font("Helvetica", "B", 9 if k != "Validade" else 10.5)
        pdf.set_text_color(*TEXT)
        pdf.cell(44, 4.6, safe(v), new_x="LMARGIN", new_y="NEXT")

    pdf.image(_qr_png(str(batch.get("code", ""))), x=68, y=10, w=28, h=28)
    pdf.set_xy(66, 39)
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(32, 3, safe("Conservar refrigerado\nentre 0 e 10 °C"), align="C")
    pdf.set_xy(4, 54)
    pdf.set_font("Helvetica", "", 6)
    pdf.cell(92, 3, safe("Produto artesanal do Agreste pernambucano"), align="C")
    return bytes(pdf.output())
