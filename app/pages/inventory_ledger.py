"""T41 · Movimentações (kardex)."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.labels import label, options
from app.services import lookup_service, stock_service
from app.ui.components import empty_state, kpi_row, page_header, period_filter, safe_load
from app.ui.tables import col_custom, col_status, col_text, data_table, to_csv

page_header("Movimentações de estoque", "Kardex: cada entrada e saída com o saldo após o movimento", "inventory")

products = lookup_service.products()
pnames = {p["id"]: f"{p['name']} ({p['code']})" for p in products}
pre = st.session_state.pop("ledger_product", None)
ids = list(pnames)

f1, f2, f3 = st.columns([2.5, 2, 1.8])
product_id = f1.selectbox("Produto *", ids, index=ids.index(pre) if pre in ids else None,
                          format_func=lambda i: pnames[i], placeholder="Escolha o produto")
with f2:
    start, end = period_filter("ledger_period", default_days=30)
type_ = f3.selectbox("Tipo", [None] + options("stock_movement.type"),
                     format_func=lambda v: "Todos os tipos" if v is None else label("stock_movement.type", v))

if product_id is None:
    empty_state("Escolha um produto para ver o extrato de movimentações.", "swap_vert")
    st.stop()

rows = safe_load(stock_service.ledger, product_id, start, end, type_, default=[])
if not rows:
    empty_state("Nenhuma movimentação no período.", "swap_vert")
    st.stop()

unit = rows[0]["unit"]
inflow = sum(r["quantity"] for r in rows if r["quantity"] > 0)
outflow = -sum(r["quantity"] for r in rows if r["quantity"] < 0)
kpi_row([
    {"label": "Movimentações", "value": str(len(rows))},
    {"label": "Entradas", "value": fmt.qty(inflow, unit), "tone": "success"},
    {"label": "Saídas", "value": fmt.qty(outflow, unit), "tone": "warning"},
    {"label": "Saldo após o último", "value": fmt.qty(rows[0]["balance_after"], unit)},
])
st.write("")

columns = {
    "moved_at": col_custom("Data/hora", lambda r: fmt.datetime_br(r["moved_at"])),
    "type": col_status("Tipo", "stock_movement.type"),
    "document": col_text("Documento", "medium"),
    "batch": col_custom("Lote", lambda r: r["batch"] or "—"),
    "quantity": col_custom("Quantidade", lambda r: ("+" if r["quantity"] > 0 else "") + fmt.qty(r["quantity"], r["unit"])),
    "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"])),
    "total_value": col_custom("Valor", lambda r: fmt.brl(r["total_value"])),
    "balance_after": col_custom("Saldo após", lambda r: fmt.qty(r["balance_after"], r["unit"])),
    "reason": col_custom("Motivo", lambda r: r["reason"] or ""),
    "user_name": col_custom("Usuário", lambda r: r["user_name"] or "—"),
}
data_table(rows, columns, key="ledger_table", selectable=False)
st.download_button("Exportar CSV", to_csv(rows, columns),
                   file_name=f"kardex-{rows[0]['product']}-{start:%Y%m%d}-{end:%Y%m%d}.csv".replace(" ", "_"),
                   mime="text/csv", icon=":material/download:")
st.caption("Ordenado do mais recente para o mais antigo. Estornos aparecem como movimentos próprios — "
           "nenhum registro é apagado.")
