"""T11 · Ordenha — whole-shift milking sheet (mobile-friendly)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import labeler, options
from app.services import milking_service
from app.ui.components import (confirm_dialog, empty_state, kpi_row, page_header, period_filter, run,
                               safe_load)
from app.ui.tables import col_date, col_datetime, col_number, col_qty, col_status, col_text, data_table
from app.ui.theme import CHART_SEQUENCE

CAN_CANCEL = has_role("manager")

page_header("Ordenha", "Folha de ordenha do turno, do curral direto para o estoque de leite", "herd")

tab_sheet, tab_history, tab_animals = st.tabs(["Folha de ordenha", "Turnos registrados", "Produção por animal"])

# ======================================================================= sheet
def render_sheet() -> None:
    c1, c2 = st.columns(2)
    milking_date = c1.date_input("Data", value=fmt.today(), max_value=fmt.today(), format="DD/MM/YYYY",
                                 key="milking_date")
    default_shift = "morning" if fmt.now().hour < 12 else "afternoon"
    shift = c2.segmented_control("Turno", options("shift"), format_func=labeler("shift"),
                                 default=default_shift, required=True, key="milking_shift") or default_shift

    sheet = safe_load(milking_service.milking_sheet, milking_date, shift, default=None)
    if sheet is None:
        return
    rows = sheet["rows"]

    if sheet["already_registered"]:
        st.success(f"Turno já registrado: {fmt.qty(sheet['registered_liters'], 'L')} de "
                   f"{len([r for r in rows if r['milked_liters'] is not None])} animais. "
                   "Para corrigir, cancele o turno na aba Turnos registrados e registre novamente.")
        df = pd.DataFrame([{
            "Brinco": r["tag"], "Nome": r["name"] or "",
            "Litros": float(r["milked_liters"]) if r["milked_liters"] is not None else None,
        } for r in rows])
        st.dataframe(df, hide_index=True, width="stretch")
        return

    if not rows:
        empty_state("Nenhuma vaca em lactação. Atualize a situação dos animais em Rebanho › Animais.", "pets")
        return

    editor_key = f"sheet_{milking_date}_{shift}_{st.session_state.get('milking_form_version', 0)}"
    base = pd.DataFrame([{
        "animal_id": r["animal_id"],
        "Brinco": r["tag"],
        "Nome": r["name"] or "",
        "Média 7d (L)": float(r["avg_7d"]) if r["avg_7d"] is not None else None,
        "Litros hoje": None,
    } for r in rows])
    st.caption(f"{len(rows)} vacas em lactação · preencha os litros de cada animal "
               "(deixe em branco quem não foi ordenhada)")
    edited = st.data_editor(
        base,
        key=editor_key,
        hide_index=True,
        width="stretch",
        disabled=["Brinco", "Nome", "Média 7d (L)"],
        column_order=["Brinco", "Nome", "Média 7d (L)", "Litros hoje"],
        column_config={
            "Média 7d (L)": st.column_config.NumberColumn(format="%.1f"),
            "Litros hoje": st.column_config.NumberColumn(min_value=0.0, max_value=80.0, step=0.5, format="%.1f"),
        },
    )

    filled = edited[edited["Litros hoje"].notna() & (edited["Litros hoje"] > 0)]
    total = float(filled["Litros hoje"].sum()) if not filled.empty else 0.0
    count = len(filled)
    kpi_row([
        {"label": "Total do turno", "value": fmt.qty(total, "L")},
        {"label": "Animais ordenhados", "value": f"{count} de {len(rows)}"},
        {"label": "Média por animal", "value": fmt.qty(total / count if count else 0, "L")},
    ])

    # Possible typing errors: far from the 7-day average (warning only)
    alerts = []
    for _, r in filled.iterrows():
        avg = r["Média 7d (L)"]
        if avg and avg > 0:
            ratio = r["Litros hoje"] / avg
            if ratio < 0.5 or ratio > 1.6:
                alerts.append(f"Brinco {r['Brinco']}: {fmt.num(r['Litros hoje'], 1)} L "
                              f"(média {fmt.num(avg, 1)} L) — confira a digitação.")
    for a in alerts:
        st.warning(a, icon=":material/warning:")

    with st.expander("Qualidade do tanque (opcional)"):
        q1, q2, q3 = st.columns(3)
        temperature = q1.number_input("Temperatura (°C)", value=None, step=0.5, format="%.1f", key="mk_temp")
        acidity = q2.number_input("Acidez (°D)", value=None, step=0.5, format="%.1f", key="mk_acid")
        fat = q3.number_input("Gordura (%)", value=None, step=0.1, format="%.2f", key="mk_fat")
        antibiotic = st.radio("Teste de antibiótico", options("milk_receipt.antibiotic_test"),
                              format_func=labeler("milk_receipt.antibiotic_test"), index=2, horizontal=True,
                              key="mk_antib")
        if antibiotic == "positive":
            st.error("Com antibiótico positivo o turno será registrado como reprovado e o leite não entra no estoque.")

    def _bump_version(result) -> str:
        st.session_state["milking_form_version"] = st.session_state.get("milking_form_version", 0) + 1
        if result["status"] == "rejected":
            return f"Turno registrado como REPROVADO ({fmt.qty(result['total_liters'], 'L')})."
        return (f"Ordenha registrada: {fmt.qty(result['total_liters'], 'L')} de {result['animals']} animais "
                f"(média {fmt.qty(result['avg_per_animal'], 'L')}).")

    if st.button("Registrar ordenha do turno", type="primary", icon=":material/water_drop:",
                 width="stretch", disabled=count == 0):
        readings = [{"animal_id": int(r["animal_id"]), "liters": float(r["Litros hoje"])} for _, r in filled.iterrows()]
        run(milking_service.register_shift, milking_date, shift, readings,
            temperature_c=temperature, acidity_dornic=acidity, fat_pct=fat, antibiotic_test=antibiotic,
            success=_bump_version)


with tab_sheet:
    render_sheet()

# ======================================================================= history
with tab_history:
    start, end = period_filter("milking_hist_period", default_days=7)
    shifts = safe_load(milking_service.list_shifts, start, end, default=[])
    if not shifts:
        empty_state("Nenhum turno registrado no período.", "water_drop")
    else:
        valid = [s for s in shifts if s["status"] == "approved"]
        kpi_row([
            {"label": "Litros aprovados", "value": fmt.qty(sum(s["liters"] for s in valid), "L")},
            {"label": "Turnos", "value": str(len([s for s in shifts if s["status"] != "canceled"]))},
            {"label": "Média por turno",
             "value": fmt.qty(sum(s["liters"] for s in valid) / len(valid) if valid else 0, "L")},
        ])
        st.write("")
        selected = data_table(
            shifts,
            {
                "reference_date": col_date("Data"),
                "shift": col_status("Turno", "shift"),
                "liters": col_qty("Litros", unit_field=None, unit="L"),
                "animals": col_number("Animais", 0),
                "status": col_status("Situação", "milk_receipt.status"),
                "received_at": col_datetime("Registrado em"),
                "user_name": col_text("Por"),
            },
            key="milking_shifts",
        )
        if selected:
            with st.container(border=True):
                st.markdown(f"**Turno {fmt.date_br(selected['reference_date'])} · "
                            f"{'Manhã' if selected['shift'] == 'morning' else 'Tarde'}** — "
                            f"{fmt.qty(selected['liters'], 'L')}")
                if selected["status"] == "rejected":
                    st.caption(f"Reprovado: {selected['rejection_reason']}")
                if selected["status"] == "canceled":
                    st.caption(f"Cancelado: {selected['cancel_reason']}")
                elif CAN_CANCEL:
                    if st.button("Cancelar turno", icon=":material/cancel:"):
                        confirm_dialog(
                            "Cancelar turno de ordenha",
                            [f"retirar {fmt.qty(selected['liters'], 'L')} de leite cru do estoque"
                             if selected["status"] == "approved" else "marcar o turno reprovado como cancelado",
                             "cancelar as leituras de todos os animais do turno"],
                            lambda reason: milking_service.cancel_shift(selected["id"], reason),
                            success="Turno de ordenha cancelado.",
                            button="Cancelar turno",
                        )
                else:
                    st.caption("Somente o gerente pode cancelar um turno.")

# ======================================================================= by animal
with tab_animals:
    start, end = period_filter("milking_animal_period", default_days=30)
    prod = safe_load(milking_service.production_by_animal, start, end, default=[])
    daily = safe_load(milking_service.daily_totals, start, end, default=[])
    if not prod:
        empty_state("Sem ordenhas no período.", "pets")
    else:
        if daily:
            df = pd.DataFrame([{"Data": d["milking_date"], "Litros": float(d["liters"])} for d in daily])
            fig = px.bar(df, x="Data", y="Litros", color_discrete_sequence=CHART_SEQUENCE)
            fig.update_layout(height=260, margin=dict(l=0, r=0, t=10, b=0), plot_bgcolor="rgba(0,0,0,0)",
                              paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, width="stretch")
        data_table(
            prod,
            {
                "tag": col_text("Brinco"),
                "name": col_text("Nome"),
                "status": col_status("Situação", "animal.status"),
                "total_liters": col_qty("Total", unit_field=None, unit="L"),
                "days": col_number("Dias ordenhados", 0),
                "avg_per_day": col_qty("Média/dia", unit_field=None, unit="L"),
            },
            key="milking_by_animal",
            selectable=False,
        )
