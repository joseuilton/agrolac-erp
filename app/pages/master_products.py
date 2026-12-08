"""T82 · Produtos — tabs per category, conditional fields."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.services import product_service
from app.ui.components import (badge_html, badges, detail_grid, empty_state, kpi_row, page_header, run,
                               safe_load, status_badge)
from app.ui.tables import Col, col_bool, col_money, col_qty, col_text, data_table

CAN_EDIT = has_role("manager", "production")

CATEGORY_TABS = [
    ("finished_good", "Produtos acabados"),
    ("raw_material", "Matéria-prima"),
    ("by_product", "Subprodutos"),
    ("production_input", "Insumos de produção"),
    ("herd_input", "Insumos do rebanho"),
]


def product_form(current: dict | None = None, default_category: str = "finished_good") -> None:
    p = current or {}
    locked = bool(p.get("has_movements"))
    cats = options("product.category")
    a, b = st.columns(2)
    category = a.selectbox("Categoria *", cats, format_func=labeler("product.category"),
                           index=cats.index(p.get("category", default_category)), disabled=locked,
                           help="Bloqueada após a primeira movimentação de estoque." if locked else None,
                           key="prod_cat")
    units = options("product.unit")
    unit = b.selectbox("Unidade *", units, format_func=labeler("product.unit"),
                       index=units.index(p.get("unit", "kg")), disabled=locked,
                       help="Bloqueada após a primeira movimentação de estoque." if locked else None,
                       key="prod_unit")
    tracks_batch = category in ("finished_good", "by_product")
    finished = category == "finished_good"

    with st.form("product_form", border=False):
        a, b = st.columns([1, 3])
        code = a.text_input("Código *", value=p.get("code", ""), max_chars=20, help="Ex.: QC-001")
        name = b.text_input("Nome *", value=p.get("name", ""))
        shelf = None
        wholesale = retail = None
        if tracks_batch:
            shelf = st.number_input("Validade (dias) *", min_value=1, max_value=3650, step=1,
                                    value=int(p.get("shelf_life_days") or 30),
                                    help="Usada para calcular a validade de cada lote produzido.")
        if finished:
            a, b = st.columns(2)
            wholesale = a.number_input("Preço de atacado (R$) *", min_value=0.0, step=0.5,
                                       value=float(p.get("wholesale_price") or 0))
            retail = b.number_input("Preço de varejo (R$) *", min_value=0.0, step=0.5,
                                    value=float(p.get("retail_price") or 0))
        a, b = st.columns(2)
        weight = a.number_input("Peso por unidade (kg)", min_value=0.001, step=0.05, format="%.3f",
                                value=float(p.get("unit_weight_kg") or 1),
                                help="Usado para calcular a carga dos veículos (ex.: pote de 400 g = 0,400).")
        min_stock = b.number_input(f"Estoque mínimo ({unit})", min_value=0.0, step=1.0,
                                   value=float(p.get("min_stock") or 0),
                                   help="Abaixo deste saldo o sistema emite alerta de reposição.")
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")

    if submitted:
        data = dict(code=code, name=name, category=category, unit=unit, shelf_life_days=shelf,
                    wholesale_price=wholesale, retail_price=retail, unit_weight_kg=weight, min_stock=min_stock)

        def _msg(res):
            base = "Produto atualizado." if current else "Produto cadastrado."
            return base + (" " + " ".join(res["warnings"]) if res.get("warnings") else "")

        if current:
            run(product_service.update_product, current["id"], data, success=_msg)
        else:
            run(product_service.create_product, data, success=_msg)


@st.dialog("Novo produto", width="large")
def new_dialog(category: str):
    product_form(default_category=category)


@st.dialog("Editar produto", width="large")
def edit_dialog(product_id: int):
    product = safe_load(product_service.get_product, product_id)
    if product:
        if product["has_movements"]:
            st.info("Este produto já tem movimentações: categoria e unidade não podem mudar.")
        product_form(product)


def header_actions():
    if CAN_EDIT and st.button("Novo produto", type="primary", icon=":material/add:", width="stretch"):
        new_dialog(st.session_state.get("prod_tab") or "finished_good")


page_header("Produtos", "Leite, derivados, subprodutos e insumos", "master", header_actions)

f1, f2 = st.columns([4, 1.2])
search = f1.text_input("Buscar", placeholder="Nome ou código", label_visibility="collapsed")
active_filter = f2.selectbox("Situação", [True, False, None], label_visibility="collapsed",
                             format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])
category = st.segmented_control("Categoria", [c for c, _ in CATEGORY_TABS], default="finished_good",
                                format_func=dict(CATEGORY_TABS).get, key="prod_tab",
                                label_visibility="collapsed") or "finished_good"

rows = safe_load(product_service.list_products, search or None, category, active_filter, default=[])

if category == "finished_good" and rows:
    margins = [(r["retail_price"] - r["wholesale_price"]) / r["wholesale_price"] * 100
               for r in rows if r["wholesale_price"]]
    kpi_row([
        {"label": "Produtos", "value": str(len(rows))},
        {"label": "Abaixo do mínimo", "value": str(sum(1 for r in rows if r["balance"] < r["min_stock"])),
         "tone": "warning" if any(r["balance"] < r["min_stock"] for r in rows) else None},
        {"label": "Diferença média varejo × atacado",
         "value": fmt.pct(sum(margins) / len(margins)) if margins else "—"},
    ])
    st.write("")

if not rows:
    empty_state("Nenhum produto nesta categoria com esses filtros.", "category")
    st.stop()

columns = {"code": col_text("Código"), "name": col_text("Nome", "large"), "unit": col_text("Unid.")}
if category in ("finished_good", "by_product"):
    columns["shelf_life_days"] = Col("Validade", "custom", formatter=lambda r: f"{r['shelf_life_days']} dias")
if category == "finished_good":
    columns |= {"wholesale_price": col_money("Atacado"), "retail_price": col_money("Varejo")}
else:
    columns["average_cost"] = Col("Custo médio", "custom", formatter=lambda r: fmt.brl(r["average_cost"]))
columns |= {"balance": col_qty("Saldo"), "min_stock": col_qty("Mínimo"), "active": col_bool("Ativo")}

selected = data_table(rows, columns, key=f"products_{category}")
if selected is None:
    st.caption("Selecione um produto na tabela para ver detalhes e ações.")
    st.stop()

with st.container(border=True):
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.markdown(f"#### {selected['code']} · {selected['name']}")
        badges(status_badge("product.category", selected["category"]),
               badge_html("Ativo", "success") if selected["active"] else badge_html("Inativo", "neutral"),
               badge_html("Controla lote", "info") if selected["tracks_batch"] else "")
    with right:
        b1, b2 = st.columns(2)
        if CAN_EDIT:
            if b1.button("Editar", icon=":material/edit:", width="stretch"):
                edit_dialog(selected["id"])
            if selected["active"]:
                if b2.button("Remover", icon=":material/delete:", width="stretch",
                             help="Exclui se nunca foi usado; senão inativa (o histórico é mantido)."):
                    run(product_service.remove_product, selected["id"],
                        success=lambda r: "Produto excluído." if r == "deleted"
                        else "Produto com histórico: foi inativado.")
            elif b2.button("Reativar", icon=":material/restart_alt:", width="stretch"):
                run(product_service.reactivate_product, selected["id"], success="Produto reativado.")
    unit = selected["unit"]
    items = [
        ("Categoria", label("product.category", selected["category"])),
        ("Unidade", label("product.unit", unit)),
        ("Saldo atual", fmt.qty(selected["balance"], unit)),
        ("Estoque mínimo", fmt.qty(selected["min_stock"], unit)),
        ("Peso por unidade", fmt.qty(selected["unit_weight_kg"], "kg")),
        ("Custo médio", fmt.brl(selected["average_cost"]) + f"/{unit}"),
    ]
    if selected["tracks_batch"]:
        items.append(("Validade", f"{selected['shelf_life_days']} dias após a fabricação"))
    if selected["category"] == "finished_good":
        items += [("Preço de atacado", fmt.brl(selected["wholesale_price"]) + f"/{unit}"),
                  ("Preço de varejo", fmt.brl(selected["retail_price"]) + f"/{unit}")]
    detail_grid(items)
