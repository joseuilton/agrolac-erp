"""Producer statement PDF (extrato do fechamento quinzenal)."""

from __future__ import annotations

from app.core import fmt
from app.core.labels import label
from app.core.validation import format_document
from app.reports.base import Doc


def build_producer_statement(s: dict) -> bytes:
    doc = Doc(
        "Extrato de fornecimento de leite",
        f"Período {fmt.date_br(s['period_start'])} a {fmt.date_br(s['period_end'])}",
    )
    doc.kv([
        ("Produtor", s["supplier_name"]),
        ("CPF/CNPJ", format_document(s.get("supplier_document")) or "-"),
        ("Cidade", s.get("supplier_city") or "-"),
        ("Chave Pix", s.get("pix_key") or "-"),
        ("Situação", label("producer_settlement.status", s["status"])),
        ("Vencimento", fmt.date_br(s["due_date"])),
    ])
    rows = []
    for r in s["receipts"]:
        rows.append([
            fmt.date_br(r["reference_date"]),
            label("shift", r["shift"]) if r["shift"] else "-",
            fmt.num(r["liters"], 1),
            fmt.num(r["fat_pct"], 2) if r["fat_pct"] is not None else "-",
            fmt.num(r["acidity_dornic"], 1) if r["acidity_dornic"] is not None else "-",
            label("milk_receipt.status", r["status"]) + (f" ({r['rejection_reason']})" if r["rejection_reason"] else ""),
            fmt.brl(r["total_amount"]),
        ])
    doc.table(
        ["Data", "Turno", "Litros", "Gord. %", "Acidez", "Situação", "Valor"],
        rows,
        [22, 18, 20, 18, 18, 62, 28],
        ["L", "L", "R", "R", "R", "L", "R"],
    )
    doc.kv([
        ("Litros aprovados", fmt.num(s["approved_liters"], 1) + " L"),
        ("Litros reprovados", fmt.num(s["rejected_liters"], 1) + " L"),
        ("Gordura média", fmt.pct(s["avg_fat_pct"], 2) if s["avg_fat_pct"] is not None else "-"),
        ("Valor base", fmt.brl(s["base_amount"])),
        ("Bonificação por qualidade", fmt.brl(s["bonus_amount"])),
        ("Pagamento", "Pago em " + fmt.date_br(s["paid_on"]) if s.get("paid_on") else "Em aberto"),
    ], cols=3)
    doc.total_line("Total a receber", fmt.brl(s["total_amount"]))
    doc.ln(4)
    doc.note("Leite reprovado (antibiótico, acidez ou temperatura fora do padrão) não é pago. "
             "A bonificação é aplicada quando a gordura média ponderada atinge o mínimo definido pelo laticínio.")
    return doc.to_bytes()
