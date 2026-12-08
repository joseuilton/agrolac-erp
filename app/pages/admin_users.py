"""T90 · Usuários — who can access the system and with which role (admin only)."""

from __future__ import annotations

import streamlit as st

from app.core.auth import current_user
from app.core.labels import label, labeler, options
from app.services import admin_service
from app.ui.components import badge_html, badges, empty_state, kpi_row, page_header, run, safe_load, status_badge
from app.ui.tables import col_bool, col_datetime, col_status, col_text, data_table

ROLE_HELP = {
    "admin": "Acesso total, inclusive usuários e parâmetros.",
    "manager": "Gerente: todos os módulos operacionais e financeiros, estornos e descontos maiores.",
    "production": "Rebanho, recepção de leite, compras, produção, estoque e viagens de coleta.",
    "sales": "Balcão, pedidos, devoluções, clientes e viagens de entrega.",
    "finance": "Contas a pagar/receber, fluxo de caixa, fechamento de produtores e compras.",
}


@st.dialog("Liberar acesso")
def new_dialog():
    with st.form("user_new", border=False):
        email = st.text_input("E-mail da conta Google *", placeholder="nome@gmail.com")
        name = st.text_input("Nome *")
        role = st.selectbox("Perfil *", options("user.role"), format_func=labeler("user.role"), index=4)
        st.caption(ROLE_HELP.get(role, ""))
        submitted = st.form_submit_button("Liberar acesso", type="primary", width="stretch")
    if submitted:
        run(admin_service.create_user, email, name, role,
            success="Acesso liberado. A pessoa já pode entrar com a conta Google.")


@st.dialog("Editar usuário")
def edit_dialog(user: dict):
    st.markdown(f"**{user['email']}**")
    with st.form("user_edit", border=False):
        name = st.text_input("Nome *", value=user["name"])
        roles = options("user.role")
        role = st.selectbox("Perfil *", roles, format_func=labeler("user.role"), index=roles.index(user["role"]))
        active = st.checkbox("Ativo", value=user["active"])
        st.caption(ROLE_HELP.get(role, ""))
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        run(admin_service.update_user, user["id"], name, role, active, success="Usuário atualizado.")


def header_actions():
    if st.button("Liberar acesso", type="primary", icon=":material/person_add:", width="stretch"):
        new_dialog()


page_header("Usuários", "Quem pode entrar no sistema e com qual perfil", "admin", header_actions)

c1, c2 = st.columns([2, 1])
role_filter = c1.pills("Perfil", options("user.role"), format_func=labeler("user.role"), label_visibility="collapsed")
active_filter = c2.selectbox("Situação", [None, True, False], label_visibility="collapsed",
                             format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])

rows = safe_load(admin_service.list_users, role_filter, active_filter, default=[])
kpi_row([
    {"label": "Usuários", "value": str(len(rows))},
    {"label": "Ativos", "value": str(sum(1 for r in rows if r["active"]))},
    {"label": "Administradores", "value": str(sum(1 for r in rows if r["role"] == "admin" and r["active"]))},
])
st.write("")

with st.expander("O que cada perfil pode fazer"):
    for role, text in ROLE_HELP.items():
        st.markdown(f"- **{label('user.role', role)}** — {text}")

if not rows:
    empty_state("Nenhum usuário encontrado.", "group")
    st.stop()

selected = data_table(rows, {
    "name": col_text("Nome", "large"),
    "email": col_text("E-mail", "large"),
    "role": col_status("Perfil", "user.role"),
    "last_login_at": col_datetime("Último acesso"),
    "active": col_bool("Ativo"),
}, key="users_table")

if selected is None:
    st.caption("Selecione um usuário para editar o perfil ou inativar.")
    st.stop()

me = current_user()
with st.container(border=True):
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.markdown(f"#### {selected['name']}")
        badges(status_badge("user.role", selected["role"]),
               badge_html("Ativo", "success") if selected["active"] else badge_html("Inativo", "neutral"),
               badge_html("Você", "info") if me and me.id == selected["id"] else "")
        st.caption(selected["email"])
    with right:
        b1, b2 = st.columns(2)
        if b1.button("Editar", icon=":material/edit:", width="stretch"):
            edit_dialog(selected)
        is_me = bool(me and me.id == selected["id"])
        if selected["active"] and b2.button("Inativar", icon=":material/person_off:", width="stretch",
                                            disabled=is_me, help="Você não pode inativar a si mesmo." if is_me else
                                            "O usuário perde o acesso; o histórico é mantido."):
            run(admin_service.deactivate_user, selected["id"], success="Usuário inativado.")
