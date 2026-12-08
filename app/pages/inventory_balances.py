"""T40 · Saldos de estoque."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.labels import label
from app.services import stock_service
from app.ui.components import alert_row, empty_state, kpi_row, page_header, page_link, safe_load
from app.ui.tables import col_custom, col_date, col_status, col_text, data_table

TABS = [
    ("Produtos acabados", ["finished_good", "by_product"]),
    ("Matéria-prima e insumos", ["raw_material", "production_input"]),
    ("Rebanho", ["herd_input"]),
]


def level_of(row: dict) -> str:
    if row["min_stock"] <= 0:
        return "none" if row["balance"] > 0 else "empty"
    if row["balance"] <= 0:
        return "empty"
    return "low" if row["balance"] < row["min_stock"] else "ok"


def balances_table(rows: list[dict], key: str, finished: bool) -> dict | None:
    """Table with a progress column (level vs minimum). Returns the selected row."""
    data = []
    for r in rows:
        level = (float(r["balance"]) / float(r["min_stock"]) * 100) if r["min_stock"] > 0 else None
        item = {
            "Código": r["code"],
            "Produto": r["name"],
            "Categoria": label("product.category", r["category"]),
            "Saldo": fmt.qty(r["balance"], r["unit"]),
            "Mínimo": fmt.qty(r["min_stock"], r["unit"]) if r["min_stock"] > 0 else "—",
            "Nível vs mínimo": min(level, 300.0) if level is not None else None,
            "Situação": label("stock.level", level_of(r)),
            "Custo médio": fmt.brl(r["average_cost"]) if not r["tracks_batch"] else "por lote",
            "Valor em estoque": fmt.brl(r["stock_value"]),
        }
        if finished:
            item["Cobertura"] = (f"{fmt.num(r['coverage_days'], 0)} dias" if r["coverage_days"] is not None
                                 else "sem vendas 30d")
        data.append(item)
    df = pd.DataFrame(data)

    def _style(series):
        out = []
        for v in series:
            if v in ("Abaixo do mínimo", "Sem estoque"):
                out.append("color:#B3261E;background-color:#F9E3E1;font-weight:600")
            elif v == "Normal":
                out.append("color:#2E7D32;background-color:#E6F2E6;font-weight:600")
            else:
                out.append("color:#6B675E;background-color:#EFEAE0")
        return out

    styler = df.style.apply(_style, subset=["Situação"]).set_properties(
        subset=["Saldo", "Mínimo", "Custo médio", "Valor em estoque"], **{"text-align": "right"})
    event = st.dataframe(
        styler,
        key=key,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "Nível vs mínimo": st.column_config.ProgressColumn(
                "Nível vs mínimo", help="Saldo em relação ao estoque mínimo (100% = no mínimo).",
                min_value=0, max_value=300, format="%.0f%%"),
            "Produto": st.column_config.Column(width="medium"),
        },
    )
    sel = event.selection.rows if event and event.selection else []
    return rows[sel[0]] if sel else None


page_header("Saldos de estoque", "Quanto há de cada item, quanto vale e o que precisa de atenção", "inventory")

alerts = safe_load(stock_service.alerts, default=None)
all_rows = safe_load(stock_service.balances, default=[])

kpi_row([
    {"label": "Valor total em estoque", "value": fmt.brl(sum(r["stock_value"] for r in all_rows))},
    {"label": "Itens abaixo do mínimo", "value": str(len(alerts["below_min"]) if alerts else 0),
     "tone": "danger" if alerts and alerts["below_min"] else None},
    {"label": "Lotes a vencer", "value": str(len(alerts["expiring"]) if alerts else 0),
     "foot": f"em até {alerts['expiry_alert_days']} dias" if alerts else "",
     "tone": "warning" if alerts and alerts["expiring"] else None},
    {"label": "Lotes vencidos com saldo", "value": str(len(alerts["expired"]) if alerts else 0),
     "tone": "danger" if alerts and alerts["expired"] else None},
])

if alerts and (alerts["below_min"] or alerts["expired"]):
    with st.expander("Precisa de atenção", expanded=False, icon=":material/warning:"):
        for p in alerts["below_min"]:
            alert_row("warning", f"{p['name']} abaixo do mínimo: {fmt.qty(p['balance'], p['unit'])} "
                                 f"(mínimo {fmt.qty(p['min_stock'], p['unit'])})")
        for b in alerts["expired"]:
            alert_row("danger", f"Lote {b['code']} ({b['product']}) venceu em {fmt.date_br(b['expires_on'])} "
                                f"com {fmt.qty(b['balance'], b['unit'])} — registre o descarte.")

st.write("")
search = st.text_input("Buscar", placeholder="Nome ou código do produto", label_visibility="collapsed")
only_low = st.toggle("Mostrar só abaixo do mínimo", value=False)

tabs = st.tabs([t[0] for t in TABS])
for (title, cats), tab in zip(TABS, tabs):
    with tab:
        rows = [r for r in all_rows if r["category"] in cats
                and (not search or search.lower() in r["name"].lower() or search.lower() in r["code"].lower())
                and (not only_low or r["below_min"])]
        if not rows:
            empty_state("Nenhum item nesta categoria com esses filtros.", "inventory_2")
            continue
        finished = cats[0] == "finished_good"
        selected = balances_table(rows, f"bal_{cats[0]}", finished)
        st.caption(f"{len(rows)} itens · valor {fmt.brl(sum(r['stock_value'] for r in rows))}")
        if selected is None:
            continue
        with st.container(border=True):
            st.markdown(f"#### {selected['name']}")
            if selected["tracks_batch"]:
                batches = safe_load(stock_service.batch_balances, selected["product_id"], None, True, default=[])
                if not batches:
                    st.caption("Sem lotes com saldo.")
                else:
                    data_table(batches, {
                        "code": col_text("Lote"),
                        "manufactured_on": col_date("Fabricação"),
                        "expires_on": col_date("Validade"),
                        "days_left": col_custom("Prazo", lambda r: f"{r['days_left']} dias" if r["days_left"] >= 0
                                                else f"vencido há {-r['days_left']} d"),
                        "balance": col_custom("Saldo", lambda r: fmt.qty(r["balance"], r["unit"])),
                        "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"])),
                        "status": col_status("Situação", "batch.status"),
                    }, key=f"bal_batches_{selected['product_id']}", selectable=False)
                    page_link("app/pages/production_batches.py", "Ver rastreabilidade dos lotes",
                              ":material/qr_code_2:")
            else:
                moves = safe_load(stock_service.ledger, selected["product_id"], fmt.today() - timedelta(days=30),
                                  fmt.today(), None, 10, default=[])
                st.markdown("**Últimas movimentações (30 dias)**")
                if not moves:
                    st.caption("Sem movimentações nos últimos 30 dias.")
                else:
                    data_table(moves, {
                        "moved_at": col_custom("Data", lambda r: fmt.datetime_br(r["moved_at"])),
                        "type": col_status("Tipo", "stock_movement.type"),
                        "document": col_text("Documento"),
                        "quantity": col_custom("Quantidade", lambda r: ("+" if r["quantity"] > 0 else "")
                                               + fmt.qty(r["quantity"], r["unit"])),
                        "balance_after": col_custom("Saldo após", lambda r: fmt.qty(r["balance_after"], r["unit"])),
                    }, key=f"bal_moves_{selected['product_id']}", selectable=False)
                if st.button("Abrir o kardex completo", icon=":material/swap_vert:",
                             key=f"to_ledger_{selected['product_id']}"):
                    st.session_state["ledger_product"] = selected["product_id"]
                    st.switch_page("app/pages/inventory_ledger.py")
