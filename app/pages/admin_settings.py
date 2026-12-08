"""T91 · Parâmetros — business-rule settings grouped, with diff before saving."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.services import admin_service
from app.ui.components import empty_state, page_header, run, safe_load

CAN_EDIT = has_role()  # admin only

page_header("Parâmetros", "Limites e valores usados pelas regras de negócio", "admin")

rows = safe_load(admin_service.list_settings, default=[])
if not rows:
    empty_state("Nenhum parâmetro encontrado. Rode os seeds do banco.", "settings")
    st.stop()

st.caption("As alterações valem imediatamente para novas operações; o que já foi registrado não muda.")

groups: dict[str, list[dict]] = {}
for r in rows:
    groups.setdefault(r["group_name"], []).append(r)

new_values: dict[str, str] = {}
for group, items in groups.items():
    with st.container(border=True):
        st.markdown(f"**{group}**")
        for item in items:
            key = item["key"]
            c1, c2 = st.columns([3, 2], vertical_alignment="center")
            with c1:
                st.markdown(f"{item['description']}  \n<span class='al-muted'>{key}</span>", unsafe_allow_html=True)
                if item.get("updated_at"):
                    st.caption(f"Alterado em {fmt.datetime_br(item['updated_at'])}"
                               f"{' por ' + item['updated_by_name'] if item.get('updated_by_name') else ''}")
            with c2:
                if item["value_type"] == "boolean":
                    val = st.toggle("Valor", value=item["value"].lower() == "true", key=f"set_{key}",
                                    label_visibility="collapsed", disabled=not CAN_EDIT)
                    new_values[key] = "true" if val else "false"
                elif item["value_type"] == "number":
                    current = float(item["value"] or 0)
                    is_int = "." not in item["value"]
                    val = st.number_input("Valor", value=current, min_value=0.0,
                                          step=1.0 if is_int else 0.01, format="%.0f" if is_int else "%.2f",
                                          key=f"set_{key}", label_visibility="collapsed", disabled=not CAN_EDIT)
                    new_values[key] = str(int(round(val))) if is_int else f"{val:.4f}".rstrip("0").rstrip(".")
                else:
                    new_values[key] = st.text_input("Valor", value=item["value"], key=f"set_{key}",
                                                    label_visibility="collapsed", disabled=not CAN_EDIT)


def _norm(value: str) -> str:
    try:
        return format(float(value), "g")
    except ValueError:
        return value.strip()


changes = {r["key"]: new_values[r["key"]] for r in rows
           if r["key"] in new_values and _norm(new_values[r["key"]]) != _norm(r["value"])}

st.write("")
if changes:
    with st.container(border=True):
        st.markdown(f"**{len(changes)} alteração(ões) pendente(s)**")
        by_key = {r["key"]: r for r in rows}
        for key, value in changes.items():
            st.markdown(f"- {by_key[key]['description']}: `{by_key[key]['value']}` → `{value}`")
        if st.button("Salvar alterações", type="primary", icon=":material/save:", disabled=not CAN_EDIT):
            run(admin_service.update_settings, changes,
                success=lambda n: f"{n} parâmetro(s) atualizado(s).")
else:
    st.caption("Nenhuma alteração pendente.")
