"""T31 · Lotes e rastreabilidade."""

from __future__ import annotations

import streamlit as st

from app.core import fmt, settings
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.reports.batch_label import batch_label_pdf
from app.services import lookup_service, production_service
from app.ui.components import (badges, detail_grid, empty_state, kpi_row, page_header, safe_load,
                               status_badge)
from app.ui.tables import col_custom, col_date, col_status, col_text, data_table

CAN_DISCARD = has_role("manager", "production")
ALERT_DAYS = safe_load(settings.get_int, "stock.expiry_alert_days", 5, default=5)


def expiry_level(row: dict) -> str:
    if row["balance"] <= 0:
        return "none"
    days = row.get("days_left")
    if days is None:
        days = (row["expires_on"] - fmt.today()).days
    if days < 0:
        return "expired"
    if days <= ALERT_DAYS:
        return "soon"
    return "ok"


def days_text(row: dict) -> str:
    days = row.get("days_left")
    if days is None:
        days = (row["expires_on"] - fmt.today()).days
    if days < 0:
        return f"vencido há {-days} d"
    if days == 0:
        return "vence hoje"
    return f"{days} dias"


page_header("Lotes e rastreabilidade", "Validade, saldo e o caminho de cada lote: do leite ao cliente",
            "production")

# ----------------------------------------------------------------- filters
f1, f2, f3, f4 = st.columns([2.2, 2, 1.6, 1.4])
search = f1.text_input("Buscar", placeholder="Código do lote ou produto", label_visibility="collapsed")
products = lookup_service.products(("finished_good", "by_product"))
pnames = {p["id"]: p["name"] for p in products}
product_id = f2.selectbox("Produto", [None] + list(pnames), label_visibility="collapsed",
                          format_func=lambda i: "Todos os produtos" if i is None else pnames[i])
window = f3.selectbox("Validade", [None, 0, ALERT_DAYS, 15, 30], label_visibility="collapsed",
                      format_func=lambda d: "Qualquer validade" if d is None
                      else ("Já vencidos" if d == 0 else f"Vence em até {d} dias"))
only_balance = f4.toggle("Só com saldo", value=True)
statuses = st.pills("Situação", options("batch.status"), selection_mode="multi",
                    format_func=labeler("batch.status"), key="batch_status")

rows = safe_load(production_service.list_batches, product_id, statuses or None,
                 (-1 if window == 0 else window), only_balance, search or None, default=[])
for r in rows:
    r["expiry_level"] = expiry_level(r)

kpi_row([
    {"label": "Lotes listados", "value": str(len(rows))},
    {"label": "Vencem em breve", "value": str(sum(1 for r in rows if r["expiry_level"] == "soon")),
     "tone": "warning" if any(r["expiry_level"] == "soon" for r in rows) else None,
     "foot": f"até {ALERT_DAYS} dias"},
    {"label": "Vencidos com saldo", "value": str(sum(1 for r in rows if r["expiry_level"] == "expired")),
     "tone": "danger" if any(r["expiry_level"] == "expired" for r in rows) else None},
    {"label": "Valor em lotes", "value": fmt.brl(sum(r["balance"] * r["unit_cost"] for r in rows))},
])
st.write("")

if not rows:
    empty_state("Nenhum lote encontrado com esses filtros.", "qr_code_2")
    st.stop()

selected = data_table(
    rows,
    {
        "code": col_text("Lote"),
        "product": col_text("Produto", "medium"),
        "manufactured_on": col_date("Fabricação"),
        "expires_on": col_date("Validade"),
        "days_left": col_custom("Prazo", days_text),
        "expiry_level": col_status("Validade", "batch.expiry"),
        "balance": col_custom("Saldo / inicial",
                              lambda r: f"{fmt.qty(r['balance'], r['unit'])} / {fmt.qty(r['initial_qty'], r['unit'])}"),
        "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"])),
        "status": col_status("Situação", "batch.status"),
    },
    key="batches_table",
)

if selected is None:
    st.caption("Selecione um lote para ver a rastreabilidade e imprimir a etiqueta.")
    st.stop()

trace = safe_load(production_service.trace_batch, selected["batch_id"])
if not trace:
    st.stop()
batch, po = trace["batch"], trace["order"]
unit = batch["unit"]

with st.container(border=True):
    top_l, top_r = st.columns([3, 2], vertical_alignment="center")
    with top_l:
        st.markdown(f"#### {batch['code']} · {batch['product']}")
        badges(status_badge("batch.status", batch["status"]), status_badge("batch.expiry", expiry_level(batch)),
               status_badge("batch.kind", batch["kind"]))
    with top_r:
        b1, b2 = st.columns(2)
        data = dict(batch)
        try:
            b1.download_button("Etiqueta PDF", batch_label_pdf(data), file_name=f"etiqueta-{batch['code']}.pdf",
                               mime="application/pdf", icon=":material/qr_code_2:", width="stretch")
        except Exception:  # noqa: BLE001
            b1.caption("Etiqueta indisponível.")
        if CAN_DISCARD and batch["balance"] > 0:
            if b2.button("Descartar saldo", icon=":material/delete:", width="stretch"):
                st.session_state["adj_prefill"] = {"tab": "discard", "product_id": batch["product_id"],
                                                   "batch_id": batch["batch_id"],
                                                   "reason": "expired" if expiry_level(batch) == "expired" else "damaged"}
                st.switch_page("app/pages/inventory_adjustments.py")

    detail_grid([
        ("Fabricação", fmt.date_br(batch["manufactured_on"])),
        ("Validade", f"{fmt.date_br(batch['expires_on'])} ({days_text(batch)})"),
        ("Ordem de produção", po["code"]),
        ("Produzido", fmt.qty(batch["initial_qty"], unit)),
        ("Saldo atual", fmt.qty(batch["balance"], unit)),
        ("Vendido", fmt.qty(trace["sold_qty"], unit)),
    ])

    st.markdown("---")
    back, fwd = st.columns(2)
    with back:
        st.markdown("##### ◀ De onde veio")
        st.markdown(f"**{po['code']}** · {fmt.qty(po['raw_material_qty'], po['raw_material_unit'])} de "
                    f"{po['raw_material_name']}")
        st.caption(f"Iniciada {fmt.datetime_br(po['started_at'])} · concluída {fmt.datetime_br(po['completed_at'])}")
        if trace["consumptions"]:
            lines = []
            for c in trace["consumptions"]:
                origin = f" — lote {c['batch_code']} (da {c['source_po_code']})" if c["batch_code"] else ""
                lines.append(f"- {c['product_name']}: {fmt.qty(c['consumed_qty'], c['unit'])}{origin}")
            st.markdown("\n".join(lines))
        else:
            st.caption("Sem consumo registrado.")
        mw = trace["milk_window"]
        if po["raw_material_name"] and trace["milk_window"]["sources"]:
            st.markdown(f"**Leite aprovado entre {fmt.date_br(mw['start'])} e {fmt.date_br(mw['end'])}**")
            st.caption("O leite cru não tem lote: a origem é rastreada pela janela de datas da produção.")
            st.markdown("\n".join(
                f"- {label('milk_receipt.source', s['source'])}: {s['supplier']} — "
                f"{fmt.qty(s['liters'], 'L')} ({s['receipts']} entrada(s))"
                for s in mw["sources"]
            ))
    with fwd:
        st.markdown("##### ▶ Para onde foi")
        if trace["sales"]:
            st.markdown("\n".join(
                f"- **{s['number']}** · {s['customer']} ({s['city']}) — {fmt.qty(s['quantity'], unit)} · "
                f"{fmt.date_br(s['invoiced_at'])}"
                for s in trace["sales"]
            ))
        else:
            st.caption("Nenhuma venda deste lote ainda.")
        if trace["used_in_production"]:
            st.markdown("**Usado como matéria-prima**")
            st.markdown("\n".join(
                f"- {u['code']} · {u['product']} — {fmt.qty(u['consumed_qty'], unit)}"
                for u in trace["used_in_production"]
            ))
        if trace["returns"]:
            st.markdown("**Devoluções**")
            st.markdown("\n".join(
                f"- {r['number']} ({r['sale_number']}, {r['customer']}) — {fmt.qty(r['quantity'], unit)} · "
                f"{label('sale_return.reason', r['reason'])} · {label('sale_return_item.destination', r['destination'])}"
                for r in trace["returns"]
            ))
