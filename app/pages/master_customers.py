"""T80 · Clientes — list + detail pattern (reference implementation for other pages)."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.core.validation import format_document
from app.services import customer_service, lookup_service
from app.ui.components import (badge_html, badges, detail_grid, empty_state, kpi_row, page_header, run,
                               safe_load, status_badge)
from app.ui.tables import col_bool, col_money, col_status, col_text, data_table

CAN_EDIT = has_role("manager", "sales")
REGION_CITIES = ["Venturosa", "Pedra", "Alagoinha", "Arcoverde", "Pesqueira", "Buíque",
                 "Sanharó", "Belo Jardim", "Caruaru", "São Bento do Una"]


def customer_form(current: dict | None = None) -> None:
    """Create/edit form rendered inside a dialog."""
    c = current or {}
    routes = lookup_service.routes("delivery")
    route_ids = [None] + [r["id"] for r in routes]
    route_names = {r["id"]: r["name"] for r in routes}

    with st.form("customer_form", border=False):
        st.markdown("**Identificação**")
        a, b = st.columns([1, 2])
        type_ = a.selectbox("Tipo *", options("customer.type"), format_func=labeler("customer.type"),
                            index=options("customer.type").index(c.get("type", "wholesale")))
        name = b.text_input("Nome / Razão social *", value=c.get("name", ""))
        a, b = st.columns(2)
        trade_name = a.text_input("Nome fantasia", value=c.get("trade_name") or "")
        document = b.text_input("CPF/CNPJ", value=format_document(c.get("document")),
                                help="Somente números ou com pontuação. Validamos os dígitos.")
        st.markdown("**Contato e endereço**")
        a, b = st.columns(2)
        phone = a.text_input("Telefone", value=c.get("phone") or "")
        email = b.text_input("E-mail", value=c.get("email") or "")
        address = st.text_input("Endereço", value=c.get("address") or "")
        a, b, d = st.columns([2, 2, 1])
        district = a.text_input("Bairro", value=c.get("district") or "")
        city_options = sorted(set(REGION_CITIES + ([c["city"]] if c.get("city") else [])))
        city = b.selectbox("Cidade *", city_options, index=city_options.index(c.get("city", "Venturosa")),
                           accept_new_options=True)
        state = d.text_input("UF *", value=c.get("state", "PE"), max_chars=2)
        st.markdown("**Comercial**")
        a, b, d = st.columns(3)
        route_id = a.selectbox("Rota de entrega", route_ids,
                               index=route_ids.index(c.get("route_id")) if c.get("route_id") in route_ids else 0,
                               format_func=lambda i: "— sem rota —" if i is None else route_names[i])
        credit_limit = b.number_input("Limite de crédito (R$)", min_value=0.0, step=100.0,
                                      value=float(c.get("credit_limit") or 0))
        term = d.number_input("Prazo padrão (dias)", min_value=0, max_value=120, step=7,
                              value=int(c.get("payment_term_days") or 0))
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")

    if submitted:
        data = dict(type=type_, name=name, trade_name=trade_name, document=document, phone=phone,
                    email=email, address=address, district=district, city=city, state=state,
                    route_id=route_id, credit_limit=credit_limit, payment_term_days=term)
        if current:
            run(customer_service.update_customer, current["id"], data, success="Cliente atualizado.")
        else:
            run(customer_service.create_customer, data, success="Cliente cadastrado.")


@st.dialog("Novo cliente", width="large")
def new_dialog():
    customer_form()


@st.dialog("Editar cliente", width="large")
def edit_dialog(customer: dict):
    customer_form(customer)


def header_actions():
    if CAN_EDIT and st.button("Novo cliente", type="primary", icon=":material/add:", width="stretch"):
        new_dialog()


page_header("Clientes", "Mercadinhos, padarias, distribuidores e consumidores", "master", header_actions)

# ----------------------------------------------------------------- filters
f1, f2, f3, f4 = st.columns([3, 1.4, 1.6, 1.2])
search = f1.text_input("Buscar", placeholder="Nome, fantasia, CPF/CNPJ ou telefone", label_visibility="collapsed")
type_filter = f2.selectbox("Tipo", [None] + options("customer.type"), label_visibility="collapsed",
                           format_func=lambda v: "Todos os tipos" if v is None else label("customer.type", v))
cities = safe_load(customer_service.list_cities, default=[])
city_filter = f3.selectbox("Cidade", [None] + cities, label_visibility="collapsed",
                           format_func=lambda v: "Todas as cidades" if v is None else v)
active_filter = f4.selectbox("Situação", [True, False, None], label_visibility="collapsed",
                             format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])

rows = safe_load(customer_service.list_customers, search or None, type_filter, city_filter, None, active_filter,
                 default=[])

wholesale = [r for r in rows if r["type"] == "wholesale"]
kpi_row([
    {"label": "Clientes listados", "value": str(len(rows))},
    {"label": "Atacado", "value": str(len(wholesale))},
    {"label": "Limite de crédito total", "value": fmt.brl(sum(r["credit_limit"] for r in rows))},
])
st.write("")

if not rows:
    empty_state("Nenhum cliente encontrado com esses filtros.", "storefront")
    st.stop()

selected = data_table(
    rows,
    {
        "name": col_text("Nome", "large"),
        "trade_name": col_text("Fantasia"),
        "type": col_status("Tipo", "customer.type"),
        "city": col_text("Cidade"),
        "route_name": col_text("Rota"),
        "credit_limit": col_money("Limite"),
        "payment_term_days": col_text("Prazo (dias)"),
        "active": col_bool("Ativo"),
    },
    key="customers_table",
)

# ----------------------------------------------------------------- detail
if selected is None:
    st.caption("Selecione um cliente na tabela para ver detalhes e ações.")
    st.stop()

with st.container(border=True):
    top_l, top_r = st.columns([3, 2], vertical_alignment="center")
    with top_l:
        st.markdown(f"#### {selected['name']}")
        badges(status_badge("customer.type", selected["type"]),
               badge_html("Ativo", "success") if selected["active"] else badge_html("Inativo", "neutral"))
    with top_r:
        b1, b2 = st.columns(2)
        is_system = selected["id"] == customer_service.WALK_IN_CUSTOMER_ID
        if CAN_EDIT and not is_system:
            if b1.button("Editar", icon=":material/edit:", width="stretch"):
                edit_dialog(selected)
            if selected["active"]:
                if b2.button("Remover", icon=":material/delete:", width="stretch",
                             help="Exclui se nunca foi usado; senão inativa (o histórico é mantido)."):
                    run(customer_service.remove_customer, selected["id"],
                        success=lambda r: "Cliente excluído." if r == "deleted"
                        else "Cliente com histórico: foi inativado.")
            elif b2.button("Reativar", icon=":material/restart_alt:", width="stretch"):
                run(customer_service.reactivate_customer, selected["id"], success="Cliente reativado.")
        elif is_system:
            st.caption("Cliente do sistema (vendas de balcão sem cadastro).")

    tab_data, tab_credit = st.tabs(["Dados", "Crédito e histórico"])
    with tab_data:
        detail_grid([
            ("CPF/CNPJ", format_document(selected["document"]) or "—"),
            ("Telefone", selected["phone"] or "—"),
            ("E-mail", selected["email"] or "—"),
            ("Endereço", f"{selected['address'] or '—'} {('· ' + selected['district']) if selected['district'] else ''}"),
            ("Cidade", f"{selected['city']}/{selected['state']}"),
            ("Rota de entrega", selected["route_name"] or "—"),
        ])
    with tab_credit:
        pos = safe_load(customer_service.credit_position, selected["id"])
        hist = safe_load(customer_service.purchase_history, selected["id"])
        if pos:
            blocked = pos["blocked_for_installments"]
            kpi_row([
                {"label": "Limite", "value": fmt.brl(pos["credit_limit"])},
                {"label": "Em aberto", "value": fmt.brl(pos["open_amount"])},
                {"label": "Disponível", "value": fmt.brl(pos["available"]),
                 "tone": "danger" if pos["available"] < 0 else "success"},
                {"label": "Vencido", "value": fmt.brl(pos["overdue_amount"]),
                 "foot": f"maior atraso: {pos['max_days_overdue']} dias",
                 "tone": "danger" if pos["overdue_amount"] > 0 else None},
            ])
            if blocked:
                st.error(f"Vendas a prazo bloqueadas: há títulos vencidos há mais de "
                         f"{pos['tolerance_days']} dias. Vendas à vista continuam liberadas.")
            else:
                st.success("Cliente liberado para vendas a prazo dentro do limite.")
        if hist:
            st.caption(
                f"{hist['sales_count']} compras · total {fmt.brl(hist['total_amount'])} · "
                f"ticket médio {fmt.brl(hist['avg_ticket'])} · última compra "
                f"{fmt.date_br(hist['last_purchase']) if hist['last_purchase'] else '—'}"
            )
