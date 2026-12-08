"""Sale receipt PDF (VEN-08) — not a fiscal document."""

from __future__ import annotations

from app.core import fmt
from app.core.labels import label
from app.core.validation import format_document
from app.reports.base import Doc
from app.services import sales_service


def sale_receipt_pdf(sale_id: int) -> bytes:
    sale = sales_service.get_sale(sale_id)
    title = "Comprovante de venda" if sale["channel"] == "counter" else "Pedido / comprovante de venda"
    doc = Doc(f"{title} {sale['number']}", "Documento sem valor fiscal")
    doc.kv([
        ("Cliente", sale["customer"]),
        ("CPF/CNPJ", format_document(sale["customer_document"]) or "-"),
        ("Endereço", f"{sale['customer_address'] or '-'} - {sale['customer_city']}/{sale['customer_state']}"),
        ("Data", fmt.datetime_br(sale["invoiced_at"] or sale["ordered_at"])),
        ("Canal", label("sale.channel", sale["channel"])),
        ("Situação", label("sale.status", sale["status"])),
    ])

    rows = []
    for it in sale["items"]:
        rows.append([it["product"], fmt.qty(it["quantity"], it["unit"]), fmt.brl(it["unit_price"]),
                     fmt.pct(it["discount_pct"]), fmt.brl(it["subtotal"])])
    doc.table(["Produto", "Qtd.", "Preço", "Desc.", "Subtotal"], rows, [80, 28, 28, 20, 30],
              ["L", "R", "R", "R", "R"])
    if sale["discount_amount"]:
        doc.total_line("Descontos", fmt.brl(sale["discount_amount"]), bold=False)
    doc.total_line("Total", fmt.brl(sale["total"]))
    if sale["amount_received"] is not None:
        doc.total_line("Recebido", fmt.brl(sale["amount_received"]), bold=False)
        doc.total_line("Troco", fmt.brl(sale["change_amount"] or 0), bold=False)

    if sale["batches"]:
        doc.ln(2)
        doc.set_font("Helvetica", "B", 10)
        doc.cell(0, 6, "Lotes entregues", new_x="LMARGIN", new_y="NEXT")
        doc.table(["Produto", "Lote", "Validade", "Qtd."],
                  [[b["product"], b["batch_code"], fmt.date_br(b["expires_on"]), fmt.qty(b["quantity"], b["unit"])]
                   for b in sale["batches"]],
                  [80, 45, 30, 31], ["L", "L", "L", "R"])

    doc.ln(2)
    doc.set_font("Helvetica", "B", 10)
    doc.cell(0, 6, f"Pagamento: {label('payment_terms', sale['payment_terms'])} - "
                   f"{label('sale.payment_method', sale['payment_method'])}", new_x="LMARGIN", new_y="NEXT")
    if sale["receivables"]:
        doc.table(["Parcela", "Vencimento", "Valor", "Situação"],
                  [[f"{r['installment']}/{r['total_installments']}", fmt.date_br(r["due_date"]),
                    fmt.brl(r["net_amount"]), label("account.situation", r["situation"])]
                   for r in sale["receivables"]],
                  [30, 40, 40, 40], ["L", "L", "R", "L"])
    doc.ln(4)
    doc.note("Documento sem valor fiscal. Conserve os produtos refrigerados entre 0 °C e 8 °C.")
    return doc.to_bytes()
