"""T21 · Compras de insumos — orders, receiving (stock + payables) and cancellation."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.services import lookup_service, purchase_service
from app.ui.components import (badges, confirm_dialog, detail_grid, empty_state, kpi_row, page_header,
                               period_filter, run, safe_load, status_badge)
from app.ui.tables import (col_date, col_money, col_number, col_qty, col_status, col_text, data_table)

CAN_EDIT = has_role("manager", "production", "finance")
PURCHASABLE = ("production_input", "herd_input")


def _product_maps():
    products = safe_load(lookup_service.products, PURCHASABLE, default=[])
    by_label = {f"{p['name']} ({p['unit']})": p for p in products}
    by_id = {p["id"]: lbl for lbl, p in by_label.items()}
    return by_label, by_id


def order_form(current: dict | None = None) -> None:
    """New/edit order. Not inside st.form so the suggestion button and totals react immediately."""
    c = current or {}
    suppliers = safe_load(lookup_service.suppliers, ("inputs", "services"), default=[])
    sup_map = {s["id"]: s for s in suppliers}
    by_label, by_id = _product_maps()
    state_key = f"po_items_{c.get('id', 'new')}"

    if state_key not in st.session_state:
        if c.get("items"):
            st.session_state[state_key] = [
                {"Produto": by_id.get(i["product_id"], i["product_name"]), "Quantidade": float(i["quantity"]),
                 "Custo unitário (R$)": float(i["unit_cost"])} for i in c["items"]]
        else:
            st.session_state[state_key] = [{"Produto": None, "Quantidade": None, "Custo unitário (R$)": None}]

    a, b = st.columns(2)
    supplier_ids = list(sup_map)
    supplier_id = a.selectbox("Fornecedor *", supplier_ids, index=supplier_ids.index(c["supplier_id"])
                              if c.get("supplier_id") in supplier_ids else None, placeholder="Escolha…",
                              format_func=lambda i: f"{sup_map[i]['name']} · {sup_map[i]['city']}")
    order_date = b.date_input("Data do pedido *", value=c.get("order_date", fmt.today()), max_value=fmt.today(),
                              format="DD/MM/YYYY")
    a, b, d = st.columns(3)
    expected = a.date_input("Previsão de entrega", value=c.get("expected_date"), format="DD/MM/YYYY")
    terms = b.selectbox("Condição *", options("payment_terms"), format_func=labeler("payment_terms"),
                        index=options("payment_terms").index(c.get("payment_terms", "installments")))
    installments = d.number_input("Parcelas", min_value=1, max_value=12, step=1,
                                  value=int(c.get("installments", 1)), disabled=terms == "cash")

    st.markdown("**Itens**")
    if not current and st.button("Sugerir itens abaixo do mínimo", icon=":material/auto_awesome:"):
        suggestions = safe_load(purchase_service.suggest_below_min, default=[])
        if suggestions:
            st.session_state[state_key] = [
                {"Produto": by_id.get(s["id"]), "Quantidade": float(s["suggested_qty"]),
                 "Custo unitário (R$)": float(s["average_cost"] or 0)} for s in suggestions if by_id.get(s["id"])]
        else:
            st.info("Nenhum insumo abaixo do estoque mínimo.")

    edited = st.data_editor(
        pd.DataFrame(st.session_state[state_key]),
        key=f"{state_key}_editor_{len(st.session_state[state_key])}",
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Produto": st.column_config.SelectboxColumn(options=list(by_label), required=True, width="large"),
            "Quantidade": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.3f", required=True),
            "Custo unitário (R$)": st.column_config.NumberColumn(
                min_value=0.0, step=0.01, format="%.4f",
                help="Deixe vazio para usar o custo médio atual do produto."),
        },
    )
    items, total = [], 0.0
    for _, r in edited.iterrows():
        if not r["Produto"] or pd.isna(r["Quantidade"]):
            continue
        p = by_label[r["Produto"]]
        cost = r["Custo unitário (R$)"]
        cost = float(p["average_cost"] or 0) if cost is None or pd.isna(cost) else float(cost)
        items.append({"product_id": p["id"], "quantity": float(r["Quantidade"]), "unit_cost": cost})
        total += float(r["Quantidade"]) * cost
    st.markdown(f"**Total do pedido: {fmt.brl(total)}** · {len(items)} item(ns)")
    notes = st.text_area("Observação", value=c.get("notes") or "", height=68)

    if st.button("Salvar pedido", type="primary", width="stretch", disabled=not items or not supplier_id):
        data = dict(supplier_id=supplier_id, order_date=order_date, expected_date=expected, payment_terms=terms,
                    installments=1 if terms == "cash" else installments, notes=notes, items=items)
        st.session_state.pop(state_key, None)
        if current:
            run(purchase_service.update_order, current["id"], data, success="Pedido de compra atualizado.")
        else:
            run(purchase_service.create_order, data, success=lambda r: f"Pedido {r['number']} registrado.")


@st.dialog("Nova compra", width="large")
def new_dialog():
    order_form()


@st.dialog("Editar pedido de compra", width="large")
def edit_dialog(purchase: dict):
    order_form(purchase)


@st.dialog("Receber compra", width="large")
def receive_dialog(purchase: dict):
    st.caption(f"{purchase['number']} · {purchase['supplier_name']} · "
               f"{label('payment_terms', purchase['payment_terms'])}"
               + (f" em {purchase['installments']}x" if purchase["payment_terms"] == "installments" else ""))
    st.markdown("Confira o que chegou e ajuste quantidades ou custos se necessário.")
    df = pd.DataFrame([{
        "id": i["id"], "Produto": i["product_name"], "Unid.": i["unit"],
        "Quantidade recebida": float(i["quantity"]), "Custo unitário (R$)": float(i["unit_cost"]),
    } for i in purchase["items"]])
    edited = st.data_editor(
        df, hide_index=True, width="stretch", key=f"receive_{purchase['id']}",
        disabled=["Produto", "Unid."], column_order=["Produto", "Unid.", "Quantidade recebida", "Custo unitário (R$)"],
        column_config={
            "Quantidade recebida": st.column_config.NumberColumn(min_value=0.001, format="%.3f", required=True),
            "Custo unitário (R$)": st.column_config.NumberColumn(min_value=0.0, format="%.4f", required=True),
        },
    )
    total = float((edited["Quantidade recebida"] * edited["Custo unitário (R$)"]).sum())
    st.markdown(f"**Total recebido: {fmt.brl(total)}**")
    a, b = st.columns(2)
    received = a.date_input("Data de recebimento *", value=fmt.today(), max_value=fmt.today(),
                            min_value=purchase["order_date"], format="DD/MM/YYYY")
    invoice = b.text_input("Nº da nota fiscal", value=purchase["invoice_number"] or "")
    account_id = None
    if purchase["payment_terms"] == "cash":
        accounts = safe_load(lookup_service.financial_accounts, default=[])
        acc = {x["id"]: x for x in accounts}
        account_id = st.selectbox("Pagar com a conta *", list(acc), index=None, placeholder="Escolha…",
                                  format_func=lambda i: f"{acc[i]['name']} (saldo {fmt.brl(acc[i]['balance'])})")
        st.caption("Compra à vista: o pagamento será lançado agora na conta escolhida.")
    else:
        st.caption("As parcelas serão geradas em Contas a pagar a partir da data de recebimento.")
    adjust = [{"purchase_item_id": int(r["id"]), "quantity": float(r["Quantidade recebida"]),
               "unit_cost": float(r["Custo unitário (R$)"])} for _, r in edited.iterrows()]
    if st.button("Confirmar recebimento", type="primary", width="stretch",
                 disabled=purchase["payment_terms"] == "cash" and not account_id):
        run(purchase_service.receive, purchase["id"], received, invoice or None, adjust, account_id,
            success=lambda r: f"Compra recebida: estoque atualizado e {r['payables']} conta(s) a pagar gerada(s).")


def header_actions():
    if CAN_EDIT and st.button("Nova compra", type="primary", icon=":material/add:", width="stretch"):
        st.session_state.pop("po_items_new", None)
        new_dialog()


page_header("Compras de insumos", "Pedidos, recebimento e contas a pagar de insumos de produção e do rebanho",
            "purchasing", header_actions)

f1, f2, f3 = st.columns([2, 2, 1.4])
with f1:
    start, end = period_filter("purchase_period", default_days=90)
suppliers = safe_load(lookup_service.suppliers, ("inputs", "services"), default=[])
sup_names = {s["id"]: s["name"] for s in suppliers}
supplier_f = f2.selectbox("Fornecedor", [None] + list(sup_names),
                          format_func=lambda x: "Todos os fornecedores" if x is None else sup_names[x])
status_f = f3.selectbox("Situação", [None] + options("purchase.status"),
                        format_func=lambda x: "Todas" if x is None else label("purchase.status", x))

rows = safe_load(purchase_service.list_purchases, start, end, supplier_f, status_f, default=[])
valid = [r for r in rows if r["status"] != "canceled"]
kpi_row([
    {"label": "Compras no período", "value": str(len(valid))},
    {"label": "Aguardando recebimento", "value": str(len([r for r in rows if r["status"] == "ordered"])),
     "tone": "warning" if any(r["status"] == "ordered" for r in rows) else None},
    {"label": "Valor recebido", "value": fmt.brl(sum(r["total_amount"] for r in rows if r["status"] == "received"))},
])
st.write("")

if not rows:
    empty_state("Nenhuma compra registrada neste período.", "shopping_cart")
    st.stop()

selected = data_table(
    rows,
    {
        "number": col_text("Nº"),
        "supplier_name": col_text("Fornecedor", "large"),
        "order_date": col_date("Pedido"),
        "received_date": col_date("Recebida em"),
        "items_count": col_number("Itens", 0),
        "payment_terms": col_status("Condição", "payment_terms"),
        "total_amount": col_money("Total"),
        "status": col_status("Situação", "purchase.status"),
    },
    key="purchases_table",
)

if selected is None:
    st.caption("Selecione uma compra para ver itens, parcelas e ações.")
    st.stop()

purchase = safe_load(purchase_service.get_purchase, selected["id"])
if not purchase:
    st.stop()

with st.container(border=True):
    top_l, top_r = st.columns([3, 2.4], vertical_alignment="center")
    with top_l:
        st.markdown(f"#### {purchase['number']} · {purchase['supplier_name']}")
        badges(status_badge("purchase.status", purchase["status"]),
               status_badge("payment_terms", purchase["payment_terms"]))
    with top_r:
        if CAN_EDIT and purchase["status"] != "canceled":
            b1, b2, b3 = st.columns(3)
            if purchase["status"] == "ordered":
                if b1.button("Receber", type="primary", icon=":material/inventory:", width="stretch"):
                    receive_dialog(purchase)
                if b2.button("Editar", icon=":material/edit:", width="stretch"):
                    st.session_state.pop(f"po_items_{purchase['id']}", None)
                    edit_dialog(purchase)
            if b3.button("Cancelar", icon=":material/cancel:", width="stretch"):
                impacts = []
                if purchase["status"] == "received":
                    impacts.append("estornar do estoque as quantidades recebidas (se ainda houver saldo)")
                    impacts.append("cancelar as contas a pagar em aberto da compra")
                    if purchase["payment_terms"] == "cash":
                        impacts.append("estornar o pagamento à vista na conta financeira")
                else:
                    impacts.append("cancelar o pedido (nada foi lançado no estoque nem no financeiro)")
                confirm_dialog(f"Cancelar compra {purchase['number']}", impacts,
                               lambda reason: purchase_service.cancel(purchase["id"], reason),
                               success="Compra cancelada.", button="Cancelar compra")

    detail_grid([
        ("Data do pedido", fmt.date_br(purchase["order_date"])),
        ("Previsão de entrega", fmt.date_br(purchase["expected_date"])),
        ("Recebida em", fmt.date_br(purchase["received_date"])),
        ("Nota fiscal", purchase["invoice_number"] or "—"),
        ("Parcelas", str(purchase["installments"])),
        ("Total", fmt.brl(purchase["total_amount"])),
    ])
    if purchase["notes"]:
        st.caption(f"Obs.: {purchase['notes']}")
    if purchase["status"] == "canceled":
        st.caption(f"Cancelada: {purchase['cancel_reason']}")

    tab_items, tab_titles = st.tabs(["Itens", "Contas a pagar"])
    with tab_items:
        data_table(purchase["items"], {
            "product_name": col_text("Produto", "large"),
            "category": col_status("Categoria", "product.category"),
            "quantity": col_qty("Quantidade"),
            "unit_cost": col_money("Custo unitário"),
            "subtotal": col_money("Subtotal"),
        }, key="purchase_items", selectable=False)
    with tab_titles:
        if purchase["payables"]:
            data_table(purchase["payables"], {
                "description": col_text("Descrição", "large"),
                "due_date": col_date("Vencimento"),
                "amount": col_money("Valor"),
                "status": col_status("Situação", "account.situation"),
                "paid_on": col_date("Pago em"),
            }, key="purchase_payables", selectable=False)
        else:
            st.caption("As contas a pagar são geradas quando a compra é recebida.")
