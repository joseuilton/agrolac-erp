"""T71 · Contas a receber (with bulk receipt)."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import streamlit as st

from app.core import fmt
from app.services import finance_service, lookup_service
from app.ui.components import empty_state, page_header, run, safe_load
from app.ui.finance_widgets import RECEIVABLE, manual_dialog, summary_cards, titles_section


def header_actions():
    if st.button("Nova conta a receber", type="primary", icon=":material/add:", width="stretch"):
        manual_dialog(RECEIVABLE)


page_header("Contas a receber", "Vendas a prazo, recebimentos e cobranças", "finance", header_actions)
summary_cards(RECEIVABLE)
st.write("")

tab_titles, tab_bulk = st.tabs(["Títulos", "Baixa em lote"])

with tab_titles:
    titles_section(RECEIVABLE)

with tab_bulk:
    st.caption("Use quando o cliente paga vários títulos de uma vez. A baixa é feita pelo valor líquido de "
               "cada título, sem juros nem desconto; tudo ou nada.")
    customers = safe_load(lookup_service.customers, None, True, default=[]) or []
    names = {c["id"]: c["name"] for c in customers}
    customer_id = st.selectbox("Cliente", [None] + list(names), key="bulk_customer",
                               format_func=lambda i: "Todos os clientes" if i is None else names[i])
    rows = safe_load(finance_service.list_receivables, "open", None, None, customer_id, None, None, None,
                     default=[]) or []
    if not rows:
        empty_state("Nenhum título em aberto para este filtro.", "task_alt")
    else:
        display = pd.DataFrame([{
            "Vencimento": fmt.date_br(r["due_date"]),
            "Cliente": r["customer"],
            "Descrição": r["description"],
            "Parcela": f"{r['installment']}/{r['total_installments']}",
            "Valor": fmt.brl(r["net_amount"]),
            "Situação": "Vencida" if r["situation"] == "overdue" else "Aberta",
        } for r in rows])
        event = st.dataframe(display, key="bulk_table", hide_index=True, width="stretch",
                             on_select="rerun", selection_mode="multi-row")
        chosen = [rows[i] for i in (event.selection.rows if event and event.selection else [])]
        total = sum((r["net_amount"] for r in chosen), Decimal(0))
        accounts = safe_load(lookup_service.financial_accounts, default=[]) or []
        acc = {a["id"]: a for a in accounts}
        c1, c2, c3 = st.columns([1.2, 2, 1.6], vertical_alignment="bottom")
        on_date = c1.date_input("Data do recebimento", value=fmt.today(), max_value=fmt.today(),
                                format="DD/MM/YYYY", key="bulk_date")
        account_id = c2.selectbox("Conta financeira", list(acc), key="bulk_account",
                                  format_func=lambda i: f"{acc[i]['name']} · saldo {fmt.brl(acc[i]['balance'])}")
        with c3:
            if st.button(f"Receber {len(chosen)} título(s) · {fmt.brl(total)}", type="primary",
                         width="stretch", disabled=not chosen or account_id is None):
                run(finance_service.receive_many, [r["id"] for r in chosen], on_date, account_id,
                    success=lambda n: f"{n} título(s) recebido(s): {fmt.brl(total)}.")
