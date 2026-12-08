"""T51 · Pedidos de atacado — orders, invoicing (FEFO + credit) and delivery tracking."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.reports.sale_receipt import sale_receipt_pdf
from app.services import customer_service, lookup_service, sales_service
from app.ui.components import (badges, confirm_dialog, detail_grid, empty_state, kpi_row, page_header,
                               page_link, period_filter, run, safe_load, status_badge)
from app.ui.tables import (col_date, col_datetime, col_money, col_number, col_qty, col_status, col_text,
                            data_table)

CAN_SELL = has_role("manager", "sales")
RETURNS_PAGE = "app/pages/sales_returns.py"


# --------------------------------------------------------------------------- order form
def credit_card(customer_id: int) -> None:
    pos = safe_load(customer_service.credit_position, customer_id)
    if not pos:
        return
    with st.container(border=True):
        a, b, c, d = st.columns(4)
        a.metric("Limite", fmt.brl(pos["credit_limit"]))
        b.metric("Em aberto", fmt.brl(pos["open_amount"]))
        c.metric("Disponível", fmt.brl(pos["available"]))
        d.metric("Vencido", fmt.brl(pos["overdue_amount"]))
        if pos["blocked_for_installments"]:
            st.error(f"Bloqueado para venda a prazo: títulos vencidos há mais de {pos['tolerance_days']} dias. "
                     "Venda à vista liberada.")
        else:
            st.success("Liberado para venda a prazo dentro do limite.")


def order_form(current: dict | None = None) -> None:
    key = f"order_{current['id'] if current else 'new'}"
    customers = lookup_service.customers("wholesale")
    if not customers:
        st.warning("Cadastre clientes do tipo Atacado antes de registrar pedidos.")
        return
    cust_ids = [c["id"] for c in customers]
    cust_names = {c["id"]: f"{c['name']} · {c['city']}" for c in customers}
    default_idx = cust_ids.index(current["customer_id"]) if current and current["customer_id"] in cust_ids else 0
    customer_id = st.selectbox("Cliente *", cust_ids, index=default_idx, format_func=lambda i: cust_names[i],
                               key=f"{key}_customer")
    credit_card(customer_id)
    customer = next(c for c in customers if c["id"] == customer_id)

    catalog = safe_load(sales_service.catalog, default=[])
    by_name = {p["name"]: p for p in catalog}
    by_id = {p["id"]: p for p in catalog}

    st.markdown("**Itens**")
    if current:
        initial = pd.DataFrame([{"Produto": by_id[i["product_id"]]["name"] if i["product_id"] in by_id else None,
                                 "Quantidade": float(i["quantity"]), "Desconto (%)": float(i["discount_pct"])}
                                for i in current["items"]])
    else:
        initial = pd.DataFrame([{"Produto": None, "Quantidade": 0.0, "Desconto (%)": 0.0}])
    edited = st.data_editor(
        initial, num_rows="dynamic", key=f"{key}_items", width="stretch", hide_index=True,
        column_config={
            "Produto": st.column_config.SelectboxColumn("Produto", options=list(by_name), required=True,
                                                        width="large"),
            "Quantidade": st.column_config.NumberColumn("Quantidade", min_value=0.0, step=0.5, format="%.3f"),
            "Desconto (%)": st.column_config.NumberColumn("Desconto (%)", min_value=0.0, max_value=100.0,
                                                          step=1.0, format="%.1f"),
        },
    )

    items, preview, total = [], [], 0.0
    for _, row in edited.iterrows():
        name, qty = row.get("Produto"), row.get("Quantidade") or 0
        if not name or name not in by_name or not qty or qty <= 0:
            continue
        p = by_name[name]
        disc = float(row.get("Desconto (%)") or 0)
        sub = float(qty) * float(p["wholesale_price"]) * (1 - disc / 100)
        total += sub
        items.append({"product_id": p["id"], "quantity": float(qty), "discount_pct": disc})
        preview.append({
            "Produto": name, "Qtd.": fmt.qty(qty, p["unit"]), "Preço atacado": fmt.brl(p["wholesale_price"]),
            "Subtotal": fmt.brl(sub), "Disponível": fmt.qty(p["available"], p["unit"]),
            "": "⚠ falta estoque" if float(p["available"]) < float(qty) else "✓",
        })
    if preview:
        st.dataframe(pd.DataFrame(preview), hide_index=True, width="stretch")

    st.markdown("**Pagamento**")
    a, b, c, d = st.columns(4)
    terms_default = current["payment_terms"] if current else ("installments" if customer["payment_term_days"] else "cash")
    terms = a.radio("Condição", options("payment_terms"), format_func=labeler("payment_terms"),
                    index=options("payment_terms").index(terms_default), key=f"{key}_terms", horizontal=True)
    methods = options("sale.payment_method")
    method_default = current["payment_method"] if current else ("bank_slip" if terms == "installments" else "pix")
    method = b.selectbox("Forma", methods, format_func=labeler("sale.payment_method"),
                         index=methods.index(method_default), key=f"{key}_method")
    installments = c.number_input("Parcelas", 1, 12, value=int(current["installments"]) if current else 1,
                                  disabled=terms == "cash", key=f"{key}_inst")
    term_days = d.number_input("Prazo (dias)", 0, 180,
                               value=int(current["term_days"]) if current else int(customer["payment_term_days"]),
                               disabled=terms == "cash", key=f"{key}_term")
    notes = st.text_input("Observação", value=(current or {}).get("notes") or "", key=f"{key}_notes")
    st.markdown(f"<div style='text-align:right;font-size:22px;font-weight:700'>Total: {fmt.brl(total)}</div>",
                unsafe_allow_html=True)

    args = dict(customer_id=customer_id, items=items, payment_terms=terms, payment_method=method,
                installments=int(installments), term_days=int(term_days), notes=notes or None)

    def _msg(result):
        warnings = result.get("warnings") or []
        base = f"Pedido {result['number']} {'faturado' if result.get('invoiced') else 'salvo'}."
        return base + (" " + " ".join(warnings) if warnings else "")

    b1, b2 = st.columns(2)
    if current:
        if b2.button("Salvar alterações", type="primary", width="stretch", disabled=not items):
            run(sales_service.update_order, current["id"], success=_msg, **args)
    else:
        if b1.button("Salvar pedido", width="stretch", disabled=not items):
            run(sales_service.create_order, success=_msg, **args)
        if b2.button("Salvar e faturar", type="primary", width="stretch", disabled=not items):
            run(sales_service.create_order, success=_msg, invoice_now=True, **args)


@st.dialog("Novo pedido de atacado", width="large")
def new_dialog():
    order_form()


@st.dialog("Editar pedido", width="large")
def edit_dialog(sale: dict):
    order_form(sale)


def header_actions():
    if CAN_SELL and st.button("Novo pedido", type="primary", icon=":material/add:", width="stretch"):
        new_dialog()


# --------------------------------------------------------------------------- page
page_header("Pedidos de atacado", "Pedidos, faturamento e acompanhamento de entregas", "sales", header_actions)

f1, f2, f3, f4 = st.columns([2.2, 2, 1.4, 1.4])
search = f1.text_input("Buscar", placeholder="Cliente ou nº do pedido", label_visibility="collapsed")
with f2:
    start, end = period_filter("orders_period", 30, "Período")
status = f3.selectbox("Status", [None] + options("sale.status"),
                      format_func=lambda v: "Todos" if v is None else label("sale.status", v))
delivery = f4.selectbox("Entrega", [None] + [o for o in options("sale.delivery_status") if o != "not_applicable"],
                        format_func=lambda v: "Todas" if v is None else label("sale.delivery_status", v))

rows = safe_load(sales_service.list_sales, start, end, "wholesale", status, delivery, None, search or None,
                 default=[])
invoiced = [r for r in rows if r["status"] == "invoiced"]
kpi_row([
    {"label": "Pedidos no período", "value": str(len(rows))},
    {"label": "Faturado", "value": fmt.brl(sum(r["total"] for r in invoiced))},
    {"label": "A faturar", "value": str(sum(1 for r in rows if r["status"] == "order")), "tone": "warning"},
    {"label": "Aguardando entrega",
     "value": str(sum(1 for r in invoiced if r["delivery_status"] == "pending")), "tone": "info"},
])
st.write("")

if not rows:
    empty_state("Nenhum pedido neste período. Registre um novo pedido.", "receipt_long")
    st.stop()

selected = data_table(rows, {
    "number": col_text("Nº"),
    "customer": col_text("Cliente", "large"),
    "city": col_text("Cidade"),
    "ref_at": col_datetime("Data"),
    "total": col_money("Total"),
    "payment_terms": col_status("Condição", "payment_terms"),
    "status": col_status("Status", "sale.status"),
    "delivery_status": col_status("Entrega", "sale.delivery_status"),
}, key="orders_table")

if selected is None:
    st.caption("Selecione um pedido para ver detalhes e ações.")
    st.stop()

sale = safe_load(sales_service.get_sale, selected["id"])
if not sale:
    st.stop()

with st.container(border=True):
    top_l, top_r = st.columns([3, 3], vertical_alignment="center")
    with top_l:
        st.markdown(f"#### {sale['number']} · {sale['customer']}")
        badges(status_badge("sale.status", sale["status"]),
               status_badge("sale.delivery_status", sale["delivery_status"]),
               status_badge("payment_terms", sale["payment_terms"]))
    with top_r:
        cols = st.columns(3)
        st_ = sale["status"]
        if CAN_SELL and st_ == "order":
            if cols[0].button("Editar", icon=":material/edit:", width="stretch"):
                edit_dialog(sale)
            if cols[1].button("Faturar", type="primary", icon=":material/receipt:", width="stretch"):
                confirm_dialog(
                    f"Faturar {sale['number']}",
                    [f"baixar do estoque {len(sale['items'])} item(ns) pelos lotes que vencem primeiro (FEFO)",
                     f"gerar {sale['installments'] if sale['payment_terms'] == 'installments' else 1} título(s) "
                     f"a receber de {fmt.brl(sale['total'])}"
                     + (" já quitado no caixa/banco" if sale["payment_terms"] == "cash" else "")],
                    lambda _r: sales_service.invoice(sale["id"]),
                    success=f"Pedido {sale['number']} faturado.", require_reason=False, button="Faturar",
                    danger=False,
                )
        can_cancel = CAN_SELL and (st_ == "order" or (st_ == "invoiced" and sale["delivery_status"] == "pending"
                                                       and not sale["returns"]))
        if can_cancel and cols[2].button("Cancelar", icon=":material/cancel:", width="stretch"):
            impacts = ["marcar o pedido como cancelado"]
            if st_ == "invoiced":
                impacts = [f"devolver {fmt.qty(b['quantity'], b['unit'])} de {b['product']} ao lote {b['batch_code']}"
                           for b in sale["batches"]]
                impacts.append(f"cancelar {len(sale['receivables'])} título(s) a receber"
                               + (" e estornar o recebimento" if sale["payment_terms"] == "cash" else ""))
            confirm_dialog(f"Cancelar {sale['number']}", impacts,
                           lambda reason: sales_service.cancel(sale["id"], reason),
                           success=f"Pedido {sale['number']} cancelado.", button="Confirmar cancelamento")
        if st_ == "invoiced" and sale["delivery_status"] in ("delivered", "in_transit") and CAN_SELL:
            page_link(RETURNS_PAGE, "Devolução", ":material/assignment_return:", container=cols[0],
                      query_params={"venda": sale["number"]})
        if st_ != "canceled":
            if cols[1 if st_ == "invoiced" else 2].button("Comprovante", icon=":material/picture_as_pdf:",
                                                          width="stretch", key="gen_receipt"):
                st.session_state["receipt_for"] = sale["id"]
    if st.session_state.get("receipt_for") == sale["id"]:
        pdf = safe_load(sale_receipt_pdf, sale["id"])
        if pdf:
            st.download_button("Baixar PDF do comprovante", pdf, file_name=f"{sale['number']}.pdf",
                               mime="application/pdf", icon=":material/download:")

    detail_grid([
        ("Data do pedido", fmt.datetime_br(sale["ordered_at"])),
        ("Faturado em", fmt.datetime_br(sale["invoiced_at"])),
        ("Forma de pagamento", label("sale.payment_method", sale["payment_method"])),
        ("Subtotal / desconto", f"{fmt.brl(sale['subtotal'])} / {fmt.brl(sale['discount_amount'])}"),
        ("Total", fmt.brl(sale["total"])),
        ("Margem", fmt.brl(sale["total"] - sale["total_cost"]) if sale["total_cost"] is not None else "—"),
    ])
    if sale["status"] == "canceled":
        st.warning(f"Cancelado em {fmt.datetime_br(sale['canceled_at'])}: {sale['cancel_reason']}")

    t_items, t_batches, t_titles, t_delivery, t_returns = st.tabs(
        ["Itens", "Lotes baixados", "Títulos", "Entrega", "Devoluções"])
    with t_items:
        data_table(sale["items"], {
            "product": col_text("Produto", "large"), "quantity": col_qty("Quantidade"),
            "unit_price": col_money("Preço"), "discount_pct": col_number("Desc. %", 1), "subtotal": col_money("Subtotal"),
        }, key="order_items_view", selectable=False)
    with t_batches:
        if sale["batches"]:
            data_table(sale["batches"], {
                "product": col_text("Produto"), "batch_code": col_text("Lote"), "expires_on": col_date("Validade"),
                "quantity": col_qty("Quantidade"), "unit_cost": col_money("Custo unit."),
            }, key="order_batches_view", selectable=False)
        else:
            st.caption("Os lotes são definidos no faturamento (FEFO).")
    with t_titles:
        if sale["receivables"]:
            data_table(sale["receivables"], {
                "installment": col_text("Parcela"), "due_date": col_date("Vencimento"),
                "net_amount": col_money("Valor líquido"), "deducted_amount": col_money("Abatido"),
                "situation": col_status("Situação", "account.situation"), "received_on": col_date("Recebido em"),
            }, key="order_titles_view", selectable=False)
        else:
            st.caption("Títulos são gerados no faturamento.")
    with t_delivery:
        detail_grid([
            ("Situação", label("sale.delivery_status", sale["delivery_status"])),
            ("Viagem", sale["trip_number"] or "—"),
            ("Entregue em", fmt.datetime_br(sale["delivered_at"])),
        ])
    with t_returns:
        if sale["returns"]:
            data_table(sale["returns"], {
                "number": col_text("Nº"), "returned_at": col_datetime("Data"),
                "reason": col_status("Motivo", "sale_return.reason"),
                "refund_method": col_status("Tratamento", "sale_return.refund_method"),
                "total_amount": col_money("Valor"), "items_summary": col_text("Itens", "large"),
            }, key="order_returns_view", selectable=False)
        else:
            st.caption("Nenhuma devolução.")
