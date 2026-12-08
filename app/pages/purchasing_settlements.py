"""T22 · Fechamento de produtores — period → preview → confirm, plus list with statement PDF."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.labels import label, options
from app.services import lookup_service, settlement_service
from app.ui.components import (badges, confirm_dialog, detail_grid, empty_state, flash, kpi_row, page_header,
                               period_filter, safe_load, status_badge, stepper)
from app.ui.tables import col_date, col_money, col_pct, col_qty, col_status, col_text, data_table


def fortnights(today: date) -> dict[str, tuple[date, date]]:
    """Closed fortnights relative to today (1–15 and 16–end of month)."""
    def second_half(y, m):
        return date(y, m, 16), date(y, m, calendar.monthrange(y, m)[1])

    prev_month_last = today.replace(day=1) - timedelta(days=1)
    if today.day > 15:
        last = (today.replace(day=1), today.replace(day=15))
        before = second_half(prev_month_last.year, prev_month_last.month)
    else:
        last = second_half(prev_month_last.year, prev_month_last.month)
        before = (prev_month_last.replace(day=1), prev_month_last.replace(day=15))
    month = (prev_month_last.replace(day=1), prev_month_last)
    return {
        "Última quinzena fechada": last,
        "Quinzena anterior": before,
        "Mês anterior": month,
    }


page_header("Fechamento de produtores", "Pagamento quinzenal do leite com bonificação por qualidade", "purchasing")

tab_new, tab_list = st.tabs(["Novo fechamento", "Fechamentos"])

# ======================================================================= new
with tab_new:
    step = 0 if "settlement_preview" not in st.session_state else 1
    stepper(["Período", "Prévia", "Confirmação"], step)
    st.write("")

    presets = fortnights(fmt.today())
    preset = st.pills("Atalhos", list(presets) + ["Personalizado"], default="Última quinzena fechada",
                      key="st_preset") or "Personalizado"
    if preset == "Personalizado":
        rng = st.date_input("Período", value=presets["Última quinzena fechada"], max_value=fmt.today(),
                            format="DD/MM/YYYY", key="st_custom")
        start, end = (rng[0], rng[1]) if isinstance(rng, (tuple, list)) and len(rng) == 2 else presets[
            "Última quinzena fechada"]
    else:
        start, end = presets[preset]
    st.caption(f"Período: **{fmt.date_br(start)} a {fmt.date_br(end)}**")

    if st.button("Gerar prévia", icon=":material/preview:"):
        result = safe_load(settlement_service.preview, start, end, default=None)
        if result is not None:
            st.session_state["settlement_preview"] = {"start": start, "end": end, "rows": result}
            st.rerun()

    prev = st.session_state.get("settlement_preview")
    if prev:
        if (prev["start"], prev["end"]) != (start, end):
            st.warning("O período mudou desde a prévia. Gere a prévia novamente.")
        rows = prev["rows"]
        if not rows:
            empty_state("Nenhuma entrada de produtor em aberto nesse período.", "request_quote")
        else:
            st.markdown("**Prévia por produtor**")
            df = pd.DataFrame([{
                "Fechar": not r["has_overlap"],
                "supplier_id": r["supplier_id"],
                "Produtor": r["supplier_name"],
                "Litros aprovados": float(r["approved_liters"]),
                "Reprovados": float(r["rejected_liters"]),
                "Gordura média %": float(r["avg_fat_pct"]) if r["avg_fat_pct"] is not None else None,
                "Valor base": float(r["base_amount"]),
                "Bônus": float(r["bonus_amount"]),
                "Total": float(r["total_amount"]),
                "Aviso": "Já existe fechamento sobreposto" if r["has_overlap"] else "",
            } for r in rows])
            edited = st.data_editor(
                df, hide_index=True, width="stretch", key=f"st_editor_{prev['start']}_{prev['end']}",
                disabled=[c for c in df.columns if c != "Fechar"],
                column_order=["Fechar", "Produtor", "Litros aprovados", "Reprovados", "Gordura média %",
                              "Valor base", "Bônus", "Total", "Aviso"],
                column_config={
                    "Litros aprovados": st.column_config.NumberColumn(format="%.1f L"),
                    "Reprovados": st.column_config.NumberColumn(format="%.1f L"),
                    "Gordura média %": st.column_config.NumberColumn(format="%.2f"),
                    "Valor base": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Bônus": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Total": st.column_config.NumberColumn(format="R$ %.2f"),
                },
            )
            if rows:
                st.caption(f"Bônus de {fmt.brl(rows[0]['bonus_per_liter'])}/L quando a gordura média ponderada "
                           f"atinge {fmt.pct(rows[0]['fat_bonus_min'], 1)}.")
            for r in rows:
                with st.expander(f"Extrato diário · {r['supplier_name']}"):
                    data_table(r["receipts"], {
                        "reference_date": col_date("Data"),
                        "shift": col_status("Turno", "shift"),
                        "liters": col_qty("Litros", unit_field=None, unit="L"),
                        "fat_pct": col_text("Gordura %"),
                        "status": col_status("Situação", "milk_receipt.status"),
                        "rejection_reason": col_text("Motivo"),
                        "total_amount": col_money("Valor"),
                    }, key=f"st_rec_{r['supplier_id']}", selectable=False)

            chosen = edited[edited["Fechar"]]
            total = float(chosen["Total"].sum()) if not chosen.empty else 0.0
            st.divider()
            stepper(["Período", "Prévia", "Confirmação"], 2)
            a, b = st.columns([1, 2])
            due = a.date_input("Vencimento do pagamento *", value=fmt.today() + timedelta(days=5),
                               min_value=fmt.today(), format="DD/MM/YYYY", key="st_due")
            notes = b.text_input("Observação", key="st_notes")
            c1, c2 = st.columns([3, 1])
            if c1.button(f"Confirmar {len(chosen)} fechamento(s) · {fmt.brl(total)}", type="primary",
                         width="stretch", disabled=chosen.empty):
                ok, errors = 0, []
                for _, r in chosen.iterrows():
                    try:
                        settlement_service.confirm(int(r["supplier_id"]), prev["start"], prev["end"], due,
                                                   notes or None)
                        ok += 1
                    except Exception as exc:  # noqa: BLE001 — each producer is independent
                        errors.append(f"{r['Produtor']}: {getattr(exc, 'message', 'erro inesperado')}")
                st.session_state.pop("settlement_preview", None)
                if ok:
                    flash(f"{ok} fechamento(s) confirmado(s). Contas a pagar geradas no Financeiro.")
                for e in errors:
                    flash(e, icon="⚠️")
                st.rerun()
            if c2.button("Descartar prévia", width="stretch"):
                st.session_state.pop("settlement_preview", None)
                st.rerun()

# ======================================================================= list
with tab_list:
    f1, f2, f3 = st.columns([2, 2, 1.3])
    with f1:
        lstart, lend = period_filter("st_list_period", default_days=60)
    producers = safe_load(lookup_service.suppliers, ("milk_producer",), default=[])
    names = {p["id"]: p["name"] for p in producers}
    sup_f = f2.selectbox("Produtor", [None] + list(names), format_func=lambda x: "Todos" if x is None else names[x])
    status_f = f3.selectbox("Situação", [None] + options("producer_settlement.status"),
                            format_func=lambda x: "Todas" if x is None else label("producer_settlement.status", x))
    rows = safe_load(settlement_service.list_settlements, lstart, lend, sup_f, status_f, default=[])
    if not rows:
        empty_state("Nenhum fechamento no período.", "request_quote")
    else:
        confirmed = [r for r in rows if r["status"] == "confirmed"]
        kpi_row([
            {"label": "Fechamentos", "value": str(len(confirmed))},
            {"label": "Litros pagos", "value": fmt.qty(sum(r["approved_liters"] for r in confirmed), "L")},
            {"label": "Total", "value": fmt.brl(sum(r["total_amount"] for r in confirmed))},
            {"label": "Bonificações", "value": fmt.brl(sum(r["bonus_amount"] for r in confirmed))},
        ])
        st.write("")
        selected = data_table(rows, {
            "supplier_name": col_text("Produtor", "large"),
            "period_start": col_date("De"),
            "period_end": col_date("Até"),
            "approved_liters": col_qty("Litros", unit_field=None, unit="L"),
            "avg_fat_pct": col_pct("Gordura", 2),
            "total_amount": col_money("Total"),
            "due_date": col_date("Vencimento"),
            "status": col_status("Situação", "producer_settlement.status"),
            "payable_status": col_status("Pagamento", "account.situation"),
        }, key="settlements_table")

        if selected:
            with st.container(border=True):
                st.markdown(f"#### {selected['supplier_name']} · {fmt.date_br(selected['period_start'])} a "
                            f"{fmt.date_br(selected['period_end'])}")
                badges(status_badge("producer_settlement.status", selected["status"]),
                       status_badge("account.situation", selected["payable_status"]) if selected["payable_status"]
                       else "")
                detail_grid([
                    ("Litros aprovados", fmt.qty(selected["approved_liters"], "L")),
                    ("Litros reprovados", fmt.qty(selected["rejected_liters"], "L")),
                    ("Gordura média", fmt.pct(selected["avg_fat_pct"], 2) if selected["avg_fat_pct"] else "—"),
                    ("Valor base", fmt.brl(selected["base_amount"])),
                    ("Bonificação", fmt.brl(selected["bonus_amount"])),
                    ("Total", fmt.brl(selected["total_amount"])),
                ])
                a, b = st.columns(2)
                pdf = safe_load(settlement_service.statement, selected["id"])
                if pdf:
                    a.download_button("Extrato em PDF", pdf, f"extrato_{selected['id']}.pdf", "application/pdf",
                                      icon=":material/picture_as_pdf:", width="stretch")
                if selected["status"] == "confirmed":
                    if selected["payable_status"] == "paid":
                        b.caption("Pagamento já realizado: estorne no Financeiro para poder cancelar.")
                    elif b.button("Cancelar fechamento", icon=":material/cancel:", width="stretch"):
                        confirm_dialog(
                            "Cancelar fechamento",
                            [f"cancelar a conta a pagar de {fmt.brl(selected['total_amount'])}",
                             "liberar as entradas de leite para um novo fechamento"],
                            lambda reason: settlement_service.cancel(selected["id"], reason),
                            success="Fechamento cancelado.", button="Cancelar fechamento")
