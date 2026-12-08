"""T10 · Animais — herd list, detail with 30-day milk chart and status change."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.services import animal_service
from app.ui.components import (badge_html, badges, detail_grid, empty_state, kpi_row, page_header, run,
                               safe_load, status_badge)
from app.ui.tables import Col, col_date, col_status, col_text, data_table
from app.ui.theme import COLORS

CAN_EDIT = has_role("manager", "production")


def animal_form(current: dict | None = None) -> None:
    a_ = current or {}
    with st.form("animal_form", border=False):
        c1, c2, c3 = st.columns([1, 2, 2])
        tag = c1.text_input("Brinco *", value=a_.get("tag", ""))
        name = c2.text_input("Nome", value=a_.get("name") or "")
        breeds = ["Girolando", "Holandesa", "Gir Leiteiro", "Jersey", "Pardo-Suíço", "Mestiça"]
        if a_.get("breed") and a_["breed"] not in breeds:
            breeds.append(a_["breed"])
        breed = c3.selectbox("Raça", breeds, index=breeds.index(a_["breed"]) if a_.get("breed") else None,
                             placeholder="Selecione", accept_new_options=True)
        c1, c2, c3 = st.columns(3)
        birth = c1.date_input("Nascimento", value=a_.get("birth_date"), format="DD/MM/YYYY",
                              max_value=fmt.today(), min_value=date(2000, 1, 1))
        statuses = options("animal.status")
        status = c2.selectbox("Situação *", statuses, format_func=labeler("animal.status"),
                              index=statuses.index(a_.get("status", "lactating")), disabled=bool(current),
                              help="Para mudar a situação de um animal existente use 'Alterar situação'."
                              if current else None)
        calving = c3.date_input("Último parto", value=a_.get("last_calving_date"), format="DD/MM/YYYY",
                                max_value=fmt.today(), min_value=date(2000, 1, 1))
        notes = st.text_area("Observação", value=a_.get("notes") or "", height=70)
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(tag=tag, name=name, breed=breed, birth_date=birth, status=status,
                    last_calving_date=calving, notes=notes)
        if current:
            run(animal_service.update_animal, current["id"], data, success="Animal atualizado.")
        else:
            run(animal_service.create_animal, data, success="Animal cadastrado.")


@st.dialog("Novo animal", width="large")
def new_dialog():
    animal_form()


@st.dialog("Editar animal", width="large")
def edit_dialog(animal: dict):
    animal_form(animal)


@st.dialog("Alterar situação")
def status_dialog(animal: dict):
    st.markdown(f"**{animal['tag']} · {animal['name'] or ''}** — situação atual: "
                f"{label('animal.status', animal['status'])}")
    choices = [s for s in options("animal.status") if s != animal["status"]]
    new_status = st.radio("Nova situação", choices, format_func=labeler("animal.status"), horizontal=True)
    on_date = st.date_input("Data da mudança", value=fmt.today(), max_value=fmt.today(), format="DD/MM/YYYY")
    if new_status == "lactating":
        st.caption("Voltar à lactação registra esta data como o último parto.")
    if new_status == "culled":
        st.warning("Animal descartado sai do rebanho ativo e da folha de ordenha.")
    if st.button("Confirmar", type="primary", width="stretch"):
        run(animal_service.change_status, animal["id"], new_status, on_date, success="Situação alterada.")


def header_actions():
    if CAN_EDIT and st.button("Novo animal", type="primary", icon=":material/add:", width="stretch"):
        new_dialog()


page_header("Animais", "Rebanho leiteiro: situação, partos e produção", "herd", header_actions)

f1, f2, f3 = st.columns([3, 3, 1.2])
search = f1.text_input("Buscar", placeholder="Brinco, nome ou raça", label_visibility="collapsed")
status_filter = f2.pills("Situação", options("animal.status"), format_func=labeler("animal.status"),
                         label_visibility="collapsed", key="animal_status_filter")
active_filter = f3.selectbox("Ativos", [True, False, None], label_visibility="collapsed",
                             format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])

rows = safe_load(animal_service.list_animals, search or None, status_filter, active_filter, default=[])

lactating = [r for r in rows if r["status"] == "lactating"]
avg_lact = (sum(r["avg_liters_7d"] for r in lactating) / len(lactating)) if lactating else 0
kpi_row([
    {"label": "Animais", "value": str(len(rows))},
    {"label": "Em lactação", "value": str(len(lactating))},
    {"label": "Média por vaca/dia (7 dias)", "value": fmt.qty(avg_lact, "L")},
    {"label": "Produção diária do rebanho (7 dias)", "value": fmt.qty(sum(r["avg_liters_7d"] for r in rows), "L")},
])
st.write("")

if not rows:
    empty_state("Nenhum animal encontrado com esses filtros.", "pets")
    st.stop()

selected = data_table(
    rows,
    {
        "tag": col_text("Brinco"),
        "name": col_text("Nome"),
        "breed": col_text("Raça"),
        "status": col_status("Situação", "animal.status"),
        "last_calving_date": col_date("Último parto"),
        "avg_liters_7d": Col("Média L/dia (7d)", "custom",
                             formatter=lambda r: fmt.num(r["avg_liters_7d"], 1) if r["avg_liters_7d"] else "—"),
        "birth_date": Col("Idade", "custom", formatter=lambda r: (
            f"{(fmt.today() - r['birth_date']).days // 365} anos e "
            f"{((fmt.today() - r['birth_date']).days % 365) // 30} meses") if r["birth_date"] else "—"),
    },
    key="animals_table",
)

if selected is None:
    st.caption("Selecione um animal para ver a produção e as ações.")
    st.stop()

with st.container(border=True):
    left, right = st.columns([3, 3], vertical_alignment="center")
    with left:
        st.markdown(f"#### {selected['tag']} · {selected['name'] or 'sem nome'}")
        badges(status_badge("animal.status", selected["status"]),
               badge_html("Ativo", "success") if selected["active"] else badge_html("Inativo", "neutral"))
    with right:
        b1, b2, b3 = st.columns(3)
        if CAN_EDIT:
            if b1.button("Editar", icon=":material/edit:", width="stretch"):
                edit_dialog(selected)
            if selected["active"] and b2.button("Situação", icon=":material/swap_horiz:", width="stretch",
                                                help="Alterar situação (ex.: secar a vaca)"):
                status_dialog(selected)
            if selected["active"]:
                if b3.button("Remover", icon=":material/delete:", width="stretch",
                             help="Exclui se nunca foi ordenhado; senão inativa."):
                    run(animal_service.remove_animal, selected["id"],
                        success=lambda r: "Animal excluído." if r == "deleted"
                        else "Animal com histórico: foi inativado.")
            elif b3.button("Reativar", icon=":material/restart_alt:", width="stretch"):
                run(animal_service.reactivate_animal, selected["id"], success="Animal reativado.")

    detail_grid([
        ("Raça", selected["breed"] or "—"),
        ("Nascimento", fmt.date_br(selected["birth_date"])),
        ("Último parto", fmt.date_br(selected["last_calving_date"])),
        ("Dias em lactação", str((fmt.today() - selected["last_calving_date"]).days)
         if selected["last_calving_date"] and selected["status"] == "lactating" else "—"),
    ], columns=4)
    if selected["notes"]:
        st.caption(selected["notes"])

    st.markdown("**Produção dos últimos 30 dias**")
    series = safe_load(animal_service.milk_by_animal, selected["id"], 30, default=[])
    if series and any(r["total"] for r in series):
        df = pd.DataFrame(series)
        fig = go.Figure()
        fig.add_bar(x=df["day"], y=df["morning"].astype(float), name="Manhã", marker_color=COLORS["primary"])
        fig.add_bar(x=df["day"], y=df["afternoon"].astype(float), name="Tarde", marker_color=COLORS["butter"])
        fig.update_layout(barmode="stack", height=280, margin=dict(l=10, r=10, t=10, b=10),
                          legend=dict(orientation="h", y=1.1), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF",
                          yaxis_title="Litros", separators=",.")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        total = sum(float(r["total"]) for r in series)
        days_with = sum(1 for r in series if r["total"])
        st.caption(f"Total: {fmt.qty(total, 'L')} · média nos dias ordenhados: "
                   f"{fmt.qty(total / days_with if days_with else 0, 'L')}")
    else:
        st.caption("Sem ordenhas registradas nos últimos 30 dias.")
