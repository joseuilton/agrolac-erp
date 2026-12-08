"""T52 · Devoluções — return items per batch, destination preview and financial treatment (RN28)."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.services import lookup_service, sales_service
from app.ui.components import (badges, empty_state, page_header, period_filter, run, safe_load, status_badge)
from app.ui.tables import col_datetime, col_money, col_status, col_text, data_table

CAN_RETURN = has_role("manager", "sales")

page_header("Devoluções", "Produtos devolvidos por clientes: volta ao estoque ou descarte", "sales")

tab_new, tab_list = st.tabs(["Registrar devolução", "Devoluções registradas"])

with tab_new:
    preset = st.query_params.get("venda", "")
    recent = safe_load(sales_service.list_sales, fmt.today() - timedelta(days=90), fmt.today(), None, "invoiced",
                       None, None, None, default=[])
    a, b = st.columns([2, 3])
    typed = a.text_input("Nº da venda", value=preset, placeholder="PV-2026-000123 ou BL-...")
    sale_options = [None] + [r["id"] for r in recent]
    names = {r["id"]: f"{r['number']} · {r['customer']} · {fmt.brl(r['total'])}" for r in recent}
    chosen = b.selectbox("…ou escolha uma venda faturada recente", sale_options,
                         format_func=lambda i: "—" if i is None else names[i])

    sale_id = chosen or (safe_load(sales_service.find_sale, typed) if typed else None)
    if typed and not chosen and sale_id is None:
        st.warning("Venda não encontrada.")
    if not sale_id:
        st.caption("Informe a venda para listar os itens e lotes que podem ser devolvidos.")
    else:
        sale = safe_load(sales_service.get_sale, sale_id)
        if sale:
            with st.container(border=True):
                st.markdown(f"#### {sale['number']} · {sale['customer']}")
                badges(status_badge("sale.channel", sale["channel"]), status_badge("sale.status", sale["status"]),
                       status_badge("sale.delivery_status", sale["delivery_status"]))
                if sale["status"] != "invoiced":
                    st.error("Só é possível devolver vendas faturadas.")
                    st.stop()

                rows = safe_load(sales_service.returnable_items, sale_id, default=[])
                rows = [r for r in rows if r["available"] > 0]
                if not rows:
                    empty_state("Todos os itens desta venda já foram devolvidos.", "assignment_return")
                    st.stop()

                c1, c2 = st.columns(2)
                reason = c1.selectbox("Motivo *", options("sale_return.reason"), format_func=labeler("sale_return.reason"))
                refund_opts = options("sale_return.refund_method")
                default_refund = "refund" if sale["payment_terms"] == "cash" else "deduction"
                refund = c2.radio("Tratamento financeiro *", refund_opts, format_func=labeler("sale_return.refund_method"),
                                  index=refund_opts.index(default_refund), horizontal=True,
                                  help="Abater: reduz os títulos em aberto da venda. Reembolsar: devolve o dinheiro.")

                table = pd.DataFrame([{
                    "Produto": r["product"], "Lote": r["batch_code"], "Validade": fmt.date_br(r["expires_on"]),
                    "Vendido": float(r["sold"]), "Já devolvido": float(r["returned"]),
                    "A devolver": 0.0, "Unid.": r["unit"],
                    "Destino": label("sale_return_item.destination",
                                     sales_service.return_destination(reason, r["expires_on"])),
                } for r in rows])
                edited = st.data_editor(
                    table, hide_index=True, width="stretch", key=f"return_editor_{sale_id}",
                    disabled=["Produto", "Lote", "Validade", "Vendido", "Já devolvido", "Unid.", "Destino"],
                    column_config={"A devolver": st.column_config.NumberColumn(min_value=0.0, step=0.5, format="%.3f")},
                )

                items, total, problems = [], 0.0, []
                for r, (_, row) in zip(rows, edited.iterrows()):
                    qty = float(row["A devolver"] or 0)
                    if qty <= 0:
                        continue
                    if qty > float(r["available"]) + 1e-9:
                        problems.append(f"{r['product']} (lote {r['batch_code']}): máximo {fmt.qty(r['available'], r['unit'])}.")
                    items.append({"sale_item_id": r["sale_item_id"], "batch_id": r["batch_id"], "quantity": qty})
                    total += qty * float(r["unit_price"]) * (1 - float(r["discount_pct"]) / 100)
                for p in problems:
                    st.warning(p)

                account_id = None
                if refund == "refund":
                    accounts = lookup_service.financial_accounts()
                    acc_ids = [a_["id"] for a_ in accounts]
                    acc_names = {a_["id"]: f"{a_['name']} · saldo {fmt.brl(a_['balance'])}" for a_ in accounts}
                    default_acc = sale["financial_account_id"] if sale["financial_account_id"] in acc_ids else None
                    account_id = st.selectbox("Conta do reembolso", acc_ids, format_func=lambda i: acc_names[i],
                                              index=acc_ids.index(default_acc) if default_acc else 0)
                notes = st.text_input("Observação")
                st.markdown(f"<div style='text-align:right;font-size:20px;font-weight:700'>Valor da devolução: "
                            f"{fmt.brl(total)}</div>", unsafe_allow_html=True)
                if st.button("Confirmar devolução", type="primary", icon=":material/assignment_return:",
                             disabled=not CAN_RETURN or not items or bool(problems)):
                    run(sales_service.register_return, sale_id, items, reason, refund,
                        financial_account_id=account_id, notes=notes or None,
                        success=lambda r: f"Devolução {r['number']} registrada ({fmt.brl(r['total'])}).")

with tab_list:
    start, end = period_filter("returns_period", 60)
    returns = safe_load(sales_service.list_returns, start, end, default=[])
    if not returns:
        empty_state("Nenhuma devolução no período.", "assignment_return")
    else:
        data_table(returns, {
            "number": col_text("Nº"), "returned_at": col_datetime("Data"), "sale_number": col_text("Venda"),
            "customer": col_text("Cliente", "large"), "reason": col_status("Motivo", "sale_return.reason"),
            "refund_method": col_status("Tratamento", "sale_return.refund_method"),
            "total_amount": col_money("Valor"),
        }, key="returns_table", selectable=False)
