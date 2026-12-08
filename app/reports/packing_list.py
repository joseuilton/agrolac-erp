"""Packing list (romaneio) PDF for a trip (LOG-07)."""

from __future__ import annotations

from app.core import fmt
from app.core.labels import label
from app.reports.base import Doc
from app.services import trip_service


def packing_list_pdf(trip_id: int) -> bytes:
    trip = trip_service.get_trip(trip_id)
    kind = "Romaneio de entrega" if trip["type"] == "delivery" else "Romaneio de coleta"
    doc = Doc(f"{kind} {trip['number']}", f"Rota {trip['route_name']} - {fmt.date_br(trip['trip_date'])}")
    doc.kv([
        ("Veículo", f"{trip['plate']} - {trip['vehicle_description']}"),
        ("Motorista", trip["driver_name"]),
        ("Situação", label("trip.status", trip["status"])),
        ("Km inicial", fmt.num(trip["start_km"], 1) if trip["start_km"] is not None else "-"),
    ])

    if trip["type"] == "delivery":
        doc.kv([("Carga total", f"{fmt.num(trip['load_kg'], 1)} kg"),
                ("Capacidade", f"{fmt.num(trip['capacity_kg'], 1)} kg" if trip["capacity_kg"] else "-")])
        for i, s in enumerate(trip["sales"], start=1):
            doc.set_font("Helvetica", "B", 10)
            doc.cell(0, 6, doc_safe(f"{i}. {s['customer']} - pedido {s['number']} - {fmt.brl(s['total'])}"),
                     new_x="LMARGIN", new_y="NEXT")
            doc.set_font("Helvetica", "", 9)
            address = f"{s['address'] or '-'}{(', ' + s['district']) if s['district'] else ''} - {s['city']}"
            doc.cell(0, 5, doc_safe(f"Endereço: {address}   Tel.: {s['phone'] or '-'}"), new_x="LMARGIN", new_y="NEXT")
            doc.multi_cell(0, 5, doc_safe(f"Itens: {s['items_summary'] or '-'}  ({fmt.num(s['weight_kg'], 1)} kg)"))
            doc.cell(0, 6, "Recebido por: ______________________________   Assinatura / data: ____________",
                     new_x="LMARGIN", new_y="NEXT")
            doc.ln(2)
        if not trip["sales"]:
            doc.note("Nenhum pedido na carga.")
    else:
        doc.table(["Hora", "Produtor", "Litros", "Situação"],
                  [[fmt.datetime_br(r["received_at"]), r["supplier"] or "-", fmt.qty(r["liters"], "L"),
                    label("milk_receipt.status", r["status"])] for r in trip["milk_receipts"]],
                  [35, 85, 30, 36], ["L", "L", "R", "L"])
        doc.total_line("Total coletado", fmt.qty(trip["load_liters"], "L"))

    doc.ln(4)
    doc.note("Km final: ________   Combustível (R$): ________   Outras despesas (R$): ________")
    return doc.to_bytes()


def doc_safe(text: str) -> str:
    from app.reports.base import safe

    return safe(text)
