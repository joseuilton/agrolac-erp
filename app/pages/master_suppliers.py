"""T81 · Fornecedores e produtores — tabs per supplier type."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.core.validation import format_document
from app.services import lookup_service, supplier_service
from app.ui.components import (badge_html, badges, detail_grid, empty_state, kpi_row, page_header, run,
                               safe_load, status_badge)
from app.ui.tables import col_bool, col_money, col_qty, col_text, data_table

CAN_EDIT = has_role("manager", "production", "finance")
REGION_CITIES = ["Venturosa", "Pedra", "Alagoinha", "Arcoverde", "Pesqueira", "Buíque", "Sanharó",
                 "Belo Jardim", "Caruaru", "São Bento do Una", "Tupanatinga"]


def supplier_form(current: dict | None = None, default_type: str = "milk_producer") -> None:
    s = current or {}
    type_options = options("supplier.type")
    type_ = st.selectbox("Tipo *", type_options, format_func=labeler("supplier.type"),
                         index=type_options.index(s.get("type", default_type)), disabled=bool(current),
                         key="sup_type")
    is_producer = type_ == "milk_producer"
    routes = lookup_service.routes("collection")
    route_ids = [None] + [r["id"] for r in routes]
    route_names = {r["id"]: r["name"] for r in routes}

    with st.form("supplier_form", border=False):
        a, b = st.columns([2, 1])
        name = a.text_input("Nome / Razão social *", value=s.get("name", ""))
        document = b.text_input("CPF/CNPJ", value=format_document(s.get("document")))
        a, b = st.columns(2)
        phone = a.text_input("Telefone", value=s.get("phone") or "")
        email = b.text_input("E-mail", value=s.get("email") or "")
        address = st.text_input("Endereço", value=s.get("address") or "")
        a, b = st.columns([3, 1])
        city_options = sorted(set(REGION_CITIES + ([s["city"]] if s.get("city") else [])))
        city = a.selectbox("Cidade *", city_options, index=city_options.index(s.get("city", "Venturosa")),
                           accept_new_options=True)
        state = b.text_input("UF *", value=s.get("state", "PE"), max_chars=2)
        st.markdown("**Pagamento**")
        a, b, c = st.columns(3)
        pix = a.text_input("Chave Pix", value=s.get("pix_key") or "")
        term = b.number_input("Prazo de pagamento (dias)", min_value=0, max_value=120, step=5,
                              value=int(s.get("payment_term_days") or 0))
        price = None
        route_id = None
        if is_producer:
            price = c.number_input("Preço base por litro (R$) *", min_value=0.0, step=0.01, format="%.4f",
                                   value=float(s.get("base_price_per_liter") or 2.30),
                                   help="Preço acordado. Entradas já registradas mantêm o preço da época.")
            route_id = st.selectbox(
                "Linha de coleta", route_ids,
                index=route_ids.index(s.get("route_id")) if s.get("route_id") in route_ids else 0,
                format_func=lambda i: "— sem linha —" if i is None else route_names[i])
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")

    if submitted:
        data = dict(type=type_, name=name, document=document, phone=phone, email=email, address=address,
                    city=city, state=state, pix_key=pix, base_price_per_liter=price, route_id=route_id,
                    payment_term_days=term)
        if current:
            run(supplier_service.update_supplier, current["id"], data, success="Fornecedor atualizado.")
        else:
            run(supplier_service.create_supplier, data, success="Fornecedor cadastrado.")


@st.dialog("Novo fornecedor", width="large")
def new_dialog(default_type: str):
    supplier_form(default_type=default_type)


@st.dialog("Editar fornecedor", width="large")
def edit_dialog(supplier: dict):
    supplier_form(supplier)


TABS = [("milk_producer", "Produtores de leite"), ("milk_supplier", "Fornecedores de leite"),
        ("inputs", "Insumos"), ("services", "Serviços")]


def header_actions():
    if CAN_EDIT and st.button("Novo fornecedor", type="primary", icon=":material/add:", width="stretch"):
        new_dialog(st.session_state.get("sup_tab", "milk_producer"))


page_header("Fornecedores e produtores", "Produtores de leite, fornecedores de leite, insumos e serviços",
            "master", header_actions)

f1, f2 = st.columns([4, 1.2])
search = f1.text_input("Buscar", placeholder="Nome, CPF/CNPJ, telefone ou cidade", label_visibility="collapsed")
active_filter = f2.selectbox("Situação", [True, False, None], label_visibility="collapsed",
                             format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])

tab_key = st.segmented_control("Tipo", [t[0] for t in TABS], default="milk_producer",
                               format_func=dict(TABS).get, key="sup_tab", label_visibility="collapsed") \
    or "milk_producer"

rows = safe_load(supplier_service.list_suppliers, search or None, tab_key, active_filter, default=[])

if tab_key == "milk_producer":
    liters = sum(r["liters_month"] for r in rows)
    prices = [r["base_price_per_liter"] for r in rows if r["base_price_per_liter"]]
    kpi_row([
        {"label": "Produtores", "value": str(len(rows))},
        {"label": "Litros aprovados no mês", "value": fmt.qty(liters, "L")},
        {"label": "Preço base médio", "value": fmt.brl(sum(prices) / len(prices)) + "/L" if prices else "—"},
    ])
    st.write("")

if not rows:
    empty_state("Nenhum fornecedor deste tipo com esses filtros.", "agriculture")
    st.stop()

columns = {"name": col_text("Nome", "large"), "city": col_text("Cidade"), "phone": col_text("Telefone")}
if tab_key == "milk_producer":
    columns |= {
        "base_price_per_liter": col_money("Preço base/L"),
        "route_name": col_text("Linha de coleta"),
        "liters_month": col_qty("Litros no mês", unit_field=None, unit="L"),
    }
columns |= {"payment_term_days": col_text("Prazo (dias)"), "active": col_bool("Ativo")}

selected = data_table(rows, columns, key=f"suppliers_{tab_key}")

if selected is None:
    st.caption("Selecione um fornecedor na tabela para ver detalhes e ações.")
    st.stop()

with st.container(border=True):
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.markdown(f"#### {selected['name']}")
        badges(status_badge("supplier.type", selected["type"]),
               badge_html("Ativo", "success") if selected["active"] else badge_html("Inativo", "neutral"))
    with right:
        b1, b2 = st.columns(2)
        if CAN_EDIT:
            if b1.button("Editar", icon=":material/edit:", width="stretch"):
                edit_dialog(selected)
            if selected["active"]:
                if b2.button("Remover", icon=":material/delete:", width="stretch",
                             help="Exclui se nunca foi usado; senão inativa (o histórico é mantido)."):
                    run(supplier_service.remove_supplier, selected["id"],
                        success=lambda r: "Fornecedor excluído." if r == "deleted"
                        else "Fornecedor com histórico: foi inativado.")
            elif b2.button("Reativar", icon=":material/restart_alt:", width="stretch"):
                run(supplier_service.reactivate_supplier, selected["id"], success="Fornecedor reativado.")
    items = [
        ("CPF/CNPJ", format_document(selected["document"]) or "—"),
        ("Telefone", selected["phone"] or "—"),
        ("E-mail", selected["email"] or "—"),
        ("Endereço", selected["address"] or "—"),
        ("Cidade", f"{selected['city']}/{selected['state']}"),
        ("Chave Pix", selected["pix_key"] or "—"),
        ("Prazo de pagamento", f"{selected['payment_term_days']} dias"),
    ]
    if selected["type"] == "milk_producer":
        items += [
            ("Preço base", f"{fmt.brl(selected['base_price_per_liter'])}/L"),
            ("Linha de coleta", selected["route_name"] or "—"),
            ("Litros aprovados no mês", fmt.qty(selected["liters_month"], "L")),
        ]
    detail_grid(items)
    st.caption(f"Tipo: {label('supplier.type', selected['type'])}")
