"""T84 · Plano financeiro — financial categories and financial accounts."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import labeler, options
from app.services import finance_setup_service
from app.ui.components import empty_state, kpi_row, page_header, run, safe_load
from app.ui.tables import Col, col_bool, col_date, col_money, col_status, col_text, data_table

CAN_EDIT = has_role("manager", "finance")


def category_form(current: dict | None = None) -> None:
    c = current or {}
    with st.form("category_form", border=False):
        name = st.text_input("Nome *", value=c.get("name", ""))
        a, b = st.columns(2)
        types = options("financial_category.type")
        type_ = a.selectbox("Tipo *", types, format_func=labeler("financial_category.type"),
                            index=types.index(c.get("type", "expense")), disabled=bool(c.get("code")))
        groups = options("financial_category.group_name")
        group = b.selectbox("Grupo *", groups, format_func=labeler("financial_category.group_name"),
                            index=groups.index(c.get("group_name", "other")),
                            help="Agrupador usado nas análises (BI).")
        if c.get("code"):
            st.caption(f"Categoria do sistema ({c['code']}): usada automaticamente pelas integrações.")
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(name=name, type=type_, group_name=group)
        if current:
            run(finance_setup_service.update_category, current["id"], data, success="Categoria atualizada.")
        else:
            run(finance_setup_service.create_category, data, success="Categoria cadastrada.")


@st.dialog("Categoria financeira")
def category_dialog(current: dict | None = None):
    category_form(current)


def account_form(current: dict | None = None) -> None:
    a_ = current or {}
    locked = bool(a_.get("entries_count"))
    with st.form("account_form", border=False):
        a, b = st.columns([2, 1])
        name = a.text_input("Nome *", value=a_.get("name", ""), placeholder="Ex.: Caixa da loja, Banco do Brasil")
        types = options("financial_account.type")
        type_ = b.selectbox("Tipo *", types, format_func=labeler("financial_account.type"),
                            index=types.index(a_.get("type", "bank")))
        a, b = st.columns(2)
        opening = a.number_input("Saldo inicial (R$)", step=100.0, value=float(a_.get("opening_balance") or 0),
                                 disabled=locked)
        opening_date = b.date_input("Data do saldo inicial", value=a_.get("opening_balance_date") or fmt.today(),
                                    format="DD/MM/YYYY", disabled=locked)
        if locked:
            st.caption("O saldo inicial não pode mudar porque a conta já tem lançamentos.")
        allow_negative = st.checkbox("Permite saldo negativo", value=bool(a_.get("allow_negative_balance")),
                                     help="Caixa físico não deve ficar negativo; conta bancária com limite pode.")
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(name=name, type=type_, opening_balance=opening, opening_balance_date=opening_date,
                    allow_negative_balance=allow_negative)
        if current:
            run(finance_setup_service.update_account, current["id"], data, success="Conta atualizada.")
        else:
            run(finance_setup_service.create_account, data, success="Conta cadastrada.")


@st.dialog("Conta financeira", width="large")
def account_dialog(current: dict | None = None):
    account_form(current)


def _actions(row: dict, edit, remove, reactivate, entity: str, key: str, removable: bool = True):
    if not CAN_EDIT:
        return
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("Editar", icon=":material/edit:", key=f"e_{key}", width="stretch"):
        edit(row)
    if row["active"]:
        if b2.button("Remover", icon=":material/delete:", key=f"r_{key}", width="stretch", disabled=not removable,
                     help="Exclui se nunca foi usada; senão inativa." if removable
                     else "Itens do sistema não podem ser removidos."):
            run(remove, row["id"], success=lambda r: f"{entity} excluída." if r == "deleted"
                else f"{entity} com histórico: foi inativada.")
    elif b2.button("Reativar", icon=":material/restart_alt:", key=f"a_{key}", width="stretch"):
        run(reactivate, row["id"], success=f"{entity} reativada.")


page_header("Plano financeiro", "Categorias de receitas e despesas, caixas e contas bancárias", "master")

tab_acc, tab_cat = st.tabs(["Contas financeiras", "Categorias"])

with tab_acc:
    if CAN_EDIT and st.button("Nova conta", type="primary", icon=":material/add:"):
        account_dialog()
    accounts = safe_load(finance_setup_service.list_accounts, None, default=[])
    active_accounts = [a for a in accounts if a["active"]]
    kpi_row([
        {"label": "Saldo total", "value": fmt.brl(sum(a["balance"] for a in active_accounts))},
        {"label": "Em caixa", "value": fmt.brl(sum(a["balance"] for a in active_accounts if a["type"] == "cash"))},
        {"label": "Em bancos", "value": fmt.brl(sum(a["balance"] for a in active_accounts if a["type"] == "bank"))},
    ])
    st.write("")
    if not accounts:
        empty_state("Nenhuma conta financeira cadastrada.", "account_balance")
    else:
        sel = data_table(accounts, {
            "name": col_text("Conta", "large"),
            "type": col_status("Tipo", "financial_account.type"),
            "opening_balance": col_money("Saldo inicial"),
            "opening_balance_date": col_date("Desde"),
            "balance": col_money("Saldo atual"),
            "allow_negative_balance": col_bool("Permite negativo"),
            "entries_count": col_text("Lançamentos"),
            "active": col_bool("Ativa"),
        }, key="accounts_table")
        if sel:
            _actions(sel, account_dialog, finance_setup_service.remove_account,
                     finance_setup_service.reactivate_account, "Conta", f"acc_{sel['id']}")

with tab_cat:
    c1, c2, c3 = st.columns([3, 1.5, 1.2])
    if CAN_EDIT and c1.button("Nova categoria", type="primary", icon=":material/add:"):
        category_dialog()
    type_filter = c2.selectbox("Tipo", [None] + options("financial_category.type"), label_visibility="collapsed",
                               format_func=lambda v: "Receitas e despesas" if v is None
                               else labeler("financial_category.type")(v))
    act = c3.selectbox("Situação", [True, False, None], label_visibility="collapsed", key="cat_active",
                       format_func=lambda v: {True: "Ativas", False: "Inativas", None: "Todas"}[v])
    cats = safe_load(finance_setup_service.list_categories, type_filter, act, default=[])
    if not cats:
        empty_state("Nenhuma categoria encontrada.", "account_tree")
    else:
        sel = data_table(cats, {
            "name": col_text("Categoria", "large"),
            "type": col_status("Tipo", "financial_category.type"),
            "group_name": col_status("Grupo", "financial_category.group_name"),
            "code": Col("Sistema", "custom", formatter=lambda r: "Sim" if r["code"] else "—"),
            "titles_count": col_text("Títulos"),
            "active": col_bool("Ativa"),
        }, key="categories_table")
        if sel:
            _actions(sel, category_dialog, finance_setup_service.remove_category,
                     finance_setup_service.reactivate_category, "Categoria", f"cat_{sel['id']}",
                     removable=not sel["code"])
