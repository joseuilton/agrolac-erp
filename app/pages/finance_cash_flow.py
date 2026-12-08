"""T72 · Fluxo de caixa (realized + forecast, account balances, transfers)."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.core import fmt
from app.core.labels import label
from app.services import finance_service, lookup_service
from app.ui.components import empty_state, kpi_card, page_header, run, safe_load
from app.ui.theme import COLORS

GROUPING_LABELS = {"day": "Dia", "week": "Semana", "month": "Mês"}


@st.dialog("Transferir entre contas", width="medium")
def transfer_dialog(accounts: list[dict]):
    acc = {a["financial_account_id"]: a for a in accounts}
    ids = list(acc)
    fmt_acc = lambda i: f"{acc[i]['name']} · saldo {fmt.brl(acc[i]['balance'])}"  # noqa: E731
    with st.form("transfer_form", border=False):
        src = st.selectbox("De *", ids, format_func=fmt_acc)
        dst = st.selectbox("Para *", ids, index=min(1, len(ids) - 1), format_func=fmt_acc)
        c1, c2 = st.columns(2)
        amount = c1.number_input("Valor (R$) *", min_value=0.0, step=50.0)
        on_date = c2.date_input("Data *", value=fmt.today(), max_value=fmt.today(), format="DD/MM/YYYY")
        description = st.text_input("Descrição", placeholder="Ex.: Depósito do caixa da loja")
        ok = st.form_submit_button("Transferir", type="primary", width="stretch")
    if ok:
        run(finance_service.transfer, src, dst, amount, on_date, description or None,
            success=f"Transferência de {fmt.brl(amount)} registrada.")


balances = safe_load(finance_service.account_balances, default=[]) or []


def header_actions():
    if st.button("Transferir entre contas", type="primary", icon=":material/sync_alt:", width="stretch",
                 disabled=len(balances) < 2):
        transfer_dialog(balances)


page_header("Fluxo de caixa", "Entradas e saídas realizadas e previstas", "finance", header_actions)

# ----------------------------------------------------------------- balances
if balances:
    cols = st.columns(min(len(balances), 4) + 1)
    total = sum(b["balance"] for b in balances)
    for col, b in zip(cols, balances):
        with col:
            kpi_card(b["name"], fmt.brl(b["balance"]), label("financial_account.type", b["type"]),
                     "danger" if b["balance"] < 0 else None)
    with cols[-1]:
        kpi_card("Saldo total", fmt.brl(total), f"{len(balances)} conta(s)", "success" if total >= 0 else "danger")
st.write("")

# ----------------------------------------------------------------- filters
c1, c2, c3 = st.columns([2, 2, 1.4])
today = fmt.today()
period = c1.date_input("Período", value=(today - timedelta(days=30), today + timedelta(days=30)),
                       format="DD/MM/YYYY", key="cf_period")
start, end = (period[0], period[1]) if isinstance(period, (tuple, list)) and len(period) == 2 else (today, today)
accounts = {a["id"]: a["name"] for a in (safe_load(lookup_service.financial_accounts, default=[]) or [])}
account_id = c2.selectbox("Conta", [None] + list(accounts), key="cf_account",
                          format_func=lambda i: "Todas (consolidado)" if i is None else accounts[i])
grouping = c3.segmented_control("Agrupar por", list(GROUPING_LABELS), default="day", key="cf_group",
                                format_func=GROUPING_LABELS.get) or "day"

data = safe_load(finance_service.cash_flow, start, end, account_id, grouping)
if not data:
    st.stop()
if account_id is not None:
    st.caption("A previsão (títulos em aberto) é consolidada, pois os títulos só recebem conta na baixa.")

t = data["totals"]
k = st.columns(4)
with k[0]:
    kpi_card("Saldo inicial", fmt.brl(data["opening_balance"]), fmt.date_br(start))
with k[1]:
    kpi_card("Entradas realizadas", fmt.brl(t["inflows"]), f"previstas: {fmt.brl(t['forecast_inflows'])}", "success")
with k[2]:
    kpi_card("Saídas realizadas", fmt.brl(t["outflows"]), f"previstas: {fmt.brl(t['forecast_outflows'])}", "danger")
with k[3]:
    kpi_card("Saldo final projetado", fmt.brl(t["closing_balance"]), fmt.date_br(end),
             "success" if t["closing_balance"] >= 0 else "danger")

rows = data["rows"]
if not rows:
    empty_state("Sem movimentações nem previsões neste período.", "account_balance_wallet")
    st.stop()

# ----------------------------------------------------------------- chart
x = [r["bucket"] for r in rows]
fig = go.Figure()
fig.add_bar(x=x, y=[float(r["inflows"]) for r in rows], name="Entradas", marker_color=COLORS["inflow"])
fig.add_bar(x=x, y=[float(r["forecast_inflows"]) for r in rows], name="Entradas previstas",
            marker_color=COLORS["inflow"], opacity=0.45, marker_pattern_shape="/")
fig.add_bar(x=x, y=[-float(r["outflows"]) for r in rows], name="Saídas", marker_color=COLORS["outflow"])
fig.add_bar(x=x, y=[-float(r["forecast_outflows"]) for r in rows], name="Saídas previstas",
            marker_color=COLORS["outflow"], opacity=0.45, marker_pattern_shape="/")
split = next((i for i, r in enumerate(rows) if r["bucket"] >= today), len(rows))
real_x, real_y = x[: split + 1], [float(r["balance"]) for r in rows[: split + 1]]
fig.add_scatter(x=real_x, y=real_y, name="Saldo acumulado", mode="lines+markers",
                line=dict(color=COLORS["primary_dark"], width=2.5))
if split < len(rows):
    fig.add_scatter(x=x[split:], y=[float(r["balance"]) for r in rows[split:]], name="Saldo projetado",
                    mode="lines", line=dict(color=COLORS["primary_dark"], width=2, dash="dash"), opacity=0.6)
fig.update_layout(barmode="relative", height=380, margin=dict(l=10, r=10, t=10, b=10),
                  paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                  legend=dict(orientation="h", y=-0.15), font=dict(family="Inter", color=COLORS["text"]),
                  yaxis=dict(tickprefix="R$ ", gridcolor=COLORS["border"], separatethousands=True),
                  separators=",.")
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ----------------------------------------------------------------- table
fmt_bucket = {"day": fmt.date_br, "week": lambda d: f"Semana de {fmt.date_br(d)}",
              "month": lambda d: d.strftime("%m/%Y")}[grouping]
table = pd.DataFrame([{
    "Período": fmt_bucket(r["bucket"]),
    "Entradas": fmt.brl(r["inflows"]),
    "Saídas": fmt.brl(r["outflows"]),
    "Previsto (+/−)": fmt.brl(r["forecast_inflows"] - r["forecast_outflows"]),
    "Saldo": fmt.brl(r["balance"]),
} for r in rows])
st.dataframe(table, hide_index=True, width="stretch")

with st.expander("Quebra por categoria (realizado)"):
    cats = data["categories"]
    if not cats:
        st.caption("Nenhum lançamento realizado no período.")
    else:
        c_in, c_out = st.columns(2)
        for col, kind, title in ((c_in, "inflow", "Entradas"), (c_out, "outflow", "Saídas")):
            with col:
                st.markdown(f"**{title}**")
                part = [c for c in cats if c["type"] == kind]
                if not part:
                    st.caption("—")
                for c in part:
                    st.markdown(f"{c['category']}: **{fmt.brl(c['amount'])}**")
