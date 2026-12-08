"""T01 · Início — daily dashboard (PNL-01)."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app.core import fmt
from app.core.auth import current_user
from app.navigation import can_access
from app.services import dashboard_service
from app.ui.components import alert_row, kpi_card, page_link, safe_load
from app.ui.theme import COLORS

user = current_user()


def link(file: str, text: str, icon: str | None = None) -> None:
    """Page link only when the current role can open the page (unregistered pages raise)."""
    if user and can_access(user.role, file):
        page_link(f"app/pages/{file}", text, icon)


first_name = (user.name.split()[0] if user and user.name else "")
top_l, top_r = st.columns([4, 1], vertical_alignment="center")
with top_l:
    st.markdown(f"<p class='al-title'>{fmt.greeting()}, {first_name}</p>"
                f"<p class='al-sub'>{fmt.long_date().capitalize()}</p>", unsafe_allow_html=True)
with top_r:
    if st.button("Atualizar", icon=":material/refresh:", width="stretch"):
        st.rerun()

data = safe_load(dashboard_service.summary)
if not data:
    st.stop()

milk, prod, sales, logi, fin, alerts = (data["milk"], data["production"], data["sales"], data["logistics"],
                                        data["finance"], data["alerts"])

# ----------------------------------------------------------------- KPI cards
c1, c2, c3, c4 = st.columns(4)
with c1:
    kpi_card("Leite hoje", fmt.qty(milk["approved_liters"], "L", 0),
             f"{fmt.pct(milk['own_pct'], 0)} próprio · {fmt.pct(milk['rejected_pct'])} reprovado · "
             f"tanque {fmt.qty(milk['raw_balance'], 'L', 0)}",
             "danger" if milk["rejected_pct"] >= 5 else None)
with c2:
    kpi_card("Produção", f"{prod['in_progress']} OP(s) em curso",
             f"{fmt.qty(prod['kg_today'], 'kg', 1)} produzidos hoje · {prod['planned']} planejada(s)")
with c3:
    kpi_card("Vendas hoje", fmt.brl(sales["total"]),
             f"{sales['count']} venda(s) · balcão {fmt.pct(sales['counter_pct'], 0)}"
             + (" · vs. ontem" if sales["delta_pct"] is not None else ""),
             "success" if sales["total"] > 0 else None, sales["delta_pct"])
with c4:
    kpi_card("Caixa", fmt.brl(fin["cash_balance"]),
             f"a pagar hoje {fmt.brl(fin['payable_today'])} · a receber hoje {fmt.brl(fin['receivable_today'])}",
             "danger" if fin["cash_balance"] < 0 else None)

st.write("")

# ----------------------------------------------------------------- attention + shortcuts
left, right = st.columns([2.2, 1])
with left:
    with st.container(border=True):
        st.markdown("**Precisa de atenção**")
        shown = 0
        if alerts["expired_batches"]:
            alert_row("danger", f"{alerts['expired_batches']} lote(s) vencido(s) com saldo — registre o descarte")
            link("inventory_adjustments.py", "Ajustes e descartes", ":material/arrow_forward:")
            shown += 1
        if alerts["expiring_batches"]:
            alert_row("warning", f"{alerts['expiring_batches']} lote(s) vencem em até {alerts['expiry_days']} dias")
            link("production_batches.py", "Ver lotes", ":material/arrow_forward:")
            shown += 1
        if alerts["below_min"]:
            names = ", ".join(f"{i['name']} ({fmt.qty(i['balance'], i['unit'])})" for i in alerts["below_min_items"])
            alert_row("warning", f"{alerts['below_min']} item(ns) abaixo do estoque mínimo: {names}")
            link("inventory_balances.py", "Ver saldos", ":material/arrow_forward:")
            shown += 1
        if fin["overdue_receivable_count"]:
            alert_row("danger", f"{fin['overdue_receivable_count']} conta(s) a receber vencida(s) · "
                                f"{fmt.brl(fin['overdue_receivable_amount'])}")
            link("finance_receivables.py", "Cobrar", ":material/arrow_forward:")
            shown += 1
        if fin["overdue_payable_count"]:
            alert_row("danger", f"{fin['overdue_payable_count']} conta(s) a pagar vencida(s) · "
                                f"{fmt.brl(fin['overdue_payable_amount'])}")
            link("finance_payables.py", "Pagar", ":material/arrow_forward:")
            shown += 1
        if alerts["blocked_customers"]:
            alert_row("info", f"{alerts['blocked_customers']} cliente(s) bloqueado(s) para vendas a prazo")
            shown += 1
        if sales["orders_to_invoice"]:
            alert_row("warning", f"{sales['orders_to_invoice']} pedido(s) aguardando faturamento")
            link("sales_orders.py", "Ver pedidos", ":material/arrow_forward:")
            shown += 1
        if logi["pending_deliveries"]:
            alert_row("info", f"{logi['pending_deliveries']} entrega(s) aguardando viagem · "
                              f"{logi['trips_in_transit']} viagem(ns) em rota")
            link("logistics_trips.py", "Ver viagens", ":material/arrow_forward:")
            shown += 1
        if not shown:
            st.success("Tudo em dia por aqui.")

with right:
    with st.container(border=True):
        st.markdown("**Atalhos**")
        link("herd_milking.py", "Registrar ordenha", ":material/water_drop:")
        link("purchasing_milk_receipts.py", "Receber leite", ":material/local_drink:")
        link("production_orders.py", "Ordens de produção", ":material/factory:")
        link("sales_pos.py", "Nova venda no balcão", ":material/point_of_sale:")
        link("sales_orders.py", "Novo pedido de atacado", ":material/receipt_long:")
        link("finance_receivables.py", "Contas a receber", ":material/call_received:")
        link("finance_cash_flow.py", "Fluxo de caixa", ":material/account_balance_wallet:")

    if prod["by_product"]:
        with st.container(border=True):
            st.markdown("**Produzido hoje**")
            for r in prod["by_product"]:
                st.markdown(f"{r['product']}: **{fmt.qty(r['qty'], r['unit'])}**")

# ----------------------------------------------------------------- 7-day chart
series = data["series"]
if series:
    with st.container(border=True):
        st.markdown("**Últimos 7 dias — litros recebidos × kg produzidos**")
        days = [fmt.date_br(r["day"])[:5] for r in series]
        fig = go.Figure()
        fig.add_bar(x=days, y=[float(r["liters"]) for r in series], name="Litros recebidos",
                    marker_color=COLORS["primary"])
        fig.add_scatter(x=days, y=[float(r["kg"]) for r in series], name="kg produzidos", yaxis="y2",
                        mode="lines+markers", line=dict(color=COLORS["butter"], width=3))
        fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), separators=",.",
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font=dict(family="Inter", color=COLORS["text"]),
                          legend=dict(orientation="h", y=-0.2),
                          yaxis=dict(title="L", gridcolor=COLORS["border"]),
                          yaxis2=dict(title="kg", overlaying="y", side="right", showgrid=False))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
