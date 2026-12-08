"""Prévia — 2ª VA: analytical charts straight from the database views (no external data)."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.core import fmt
from app.core.labels import label
from app.services import dashboard_service
from app.ui.components import empty_state, page_header, safe_load
from app.ui.theme import CHART_SEQUENCE, COLORS

LAYOUT = dict(height=320, margin=dict(l=10, r=10, t=10, b=10), separators=",.",
              paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
              font=dict(family="Inter", color=COLORS["text"]), legend=dict(orientation="h", y=-0.2))


def month_label(d) -> str:
    return d.strftime("%m/%Y")


def show(fig: go.Figure, **layout) -> None:
    fig.update_layout(**{**LAYOUT, **layout})
    fig.update_yaxes(gridcolor=COLORS["border"])
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


page_header("Painel gerencial — prévia", "Prévia da camada de BI (2ª VA) calculada direto das views do banco",
            "analytics")
st.info("Esta página é uma **prévia** da 2ª VA: os gráficos usam apenas os dados gerados pelos módulos do ERP "
        "(views `v_sales_items`, `v_milk_received`, `v_production`, `v_accounts_receivable`).",
        icon=":material/insights:")

months = st.segmented_control("Janela de análise", [3, 6, 12], default=6, key="an_months",
                              format_func=lambda m: f"{m} meses") or 6
data = safe_load(dashboard_service.analytics_preview, months)
if not data:
    st.stop()

# ----------------------------------------------------------------- 1. revenue by channel
c1, c2 = st.columns(2)
with c1, st.container(border=True):
    st.markdown("**Faturamento mensal por canal**")
    rows = data["revenue_by_channel"]
    if not rows:
        empty_state("Sem vendas faturadas no período.", "bar_chart")
    else:
        months_x = sorted({r["month"] for r in rows})
        fig = go.Figure()
        for i, channel in enumerate(("wholesale", "counter")):
            values = {r["month"]: float(r["revenue"]) for r in rows if r["channel"] == channel}
            fig.add_bar(x=[month_label(m) for m in months_x], y=[values.get(m, 0) for m in months_x],
                        name=label("sale.channel", channel), marker_color=CHART_SEQUENCE[i])
        show(fig, barmode="stack", yaxis=dict(tickprefix="R$ "))

# ----------------------------------------------------------------- 2. margin by product
with c2, st.container(border=True):
    st.markdown("**Receita e margem por produto**")
    rows = data["margin_by_product"]
    if not rows:
        empty_state("Sem vendas faturadas no período.", "bar_chart")
    else:
        names = [r["product"] for r in rows]
        fig = go.Figure()
        fig.add_bar(y=names, x=[float(r["cost"]) for r in rows], name="Custo", orientation="h",
                    marker_color=COLORS["outflow"])
        fig.add_bar(y=names, x=[float(r["margin"]) for r in rows], name="Margem", orientation="h",
                    marker_color=COLORS["primary"],
                    text=[fmt.pct(r["margin_pct"], 0) if r["margin_pct"] is not None else "" for r in rows],
                    textposition="inside")
        show(fig, barmode="stack", xaxis=dict(tickprefix="R$ "), yaxis=dict(autorange="reversed"))

# ----------------------------------------------------------------- 3. milk by source
c3, c4 = st.columns(2)
milk = data["milk_by_source"]
with c3, st.container(border=True):
    st.markdown("**Leite recebido por origem (litros aprovados)**")
    if not milk:
        empty_state("Sem entradas de leite no período.", "water_drop")
    else:
        months_x = sorted({r["month"] for r in milk})
        fig = go.Figure()
        for i, source in enumerate(("own", "producer", "supplier")):
            values = {r["month"]: float(r["approved_liters"]) for r in milk if r["source"] == source}
            fig.add_bar(x=[month_label(m) for m in months_x], y=[values.get(m, 0) for m in months_x],
                        name=label("milk_receipt.source", source), marker_color=CHART_SEQUENCE[i])
        rejected = defaultdict(float)
        for r in milk:
            rejected[r["month"]] += float(r["rejected_liters"])
        fig.add_scatter(x=[month_label(m) for m in months_x], y=[rejected[m] for m in months_x],
                        name="Reprovado", mode="lines+markers", line=dict(color=COLORS["outflow"], dash="dot"))
        show(fig, barmode="stack", yaxis=dict(ticksuffix=" L"))

# ----------------------------------------------------------------- 4. average price per liter
with c4, st.container(border=True):
    st.markdown("**Custo médio do litro por origem**")
    if not milk:
        empty_state("Sem entradas de leite no período.", "water_drop")
    else:
        months_x = sorted({r["month"] for r in milk})
        fig = go.Figure()
        for i, source in enumerate(("own", "producer", "supplier")):
            values = {r["month"]: float(r["avg_price"]) for r in milk if r["source"] == source and r["avg_price"]}
            if values:
                fig.add_scatter(x=[month_label(m) for m in months_x], y=[values.get(m) for m in months_x],
                                name=label("milk_receipt.source", source), mode="lines+markers",
                                line=dict(color=CHART_SEQUENCE[i], width=3))
        show(fig, yaxis=dict(tickprefix="R$ ", tickformat=".2f"))
        st.caption("Leite próprio usa o custo de referência parametrizado; o custo real do rebanho "
                   "será calculado na 2ª VA (despesas do rebanho ÷ litros ordenhados).")

# ----------------------------------------------------------------- 5. yield
c5, c6 = st.columns(2)
with c5, st.container(border=True):
    st.markdown("**Rendimento: matéria-prima por unidade produzida (previsto × real)**")
    rows = data["yield_by_product"]
    if not rows:
        empty_state("Sem ordens de produção concluídas no período.", "factory")
    else:
        names = [f"{r['product']} ({r['unit']})" for r in rows]
        fig = go.Figure()
        fig.add_bar(x=names, y=[float(r["expected_ratio"] or 0) for r in rows], name="Previsto",
                    marker_color=COLORS["border"])
        fig.add_bar(x=names, y=[float(r["actual_ratio"] or 0) for r in rows], name="Real",
                    marker_color=CHART_SEQUENCE[1])
        show(fig, barmode="group")
        st.caption("Ex.: litros de leite por kg de queijo. Real acima do previsto = rendimento pior.")

# ----------------------------------------------------------------- 6. overdue by customer
with c6, st.container(border=True):
    st.markdown("**Inadimplência por cliente**")
    rows = data["overdue_by_customer"]
    if not rows:
        st.success("Nenhum título vencido. 🎉")
    else:
        st.dataframe(pd.DataFrame([{
            "Cliente": r["customer"],
            "Cidade": r["city"],
            "Títulos": r["titles"],
            "Valor vencido": fmt.brl(r["amount"]),
            "Maior atraso": f"{r['max_days']} dias",
        } for r in rows]), hide_index=True, width="stretch")
