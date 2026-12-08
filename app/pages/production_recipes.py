"""T32 · Fichas técnicas — versions per product, item editor and live simulation."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.services import lookup_service, recipe_service
from app.ui.components import (badge_html, badges, detail_grid, empty_state, page_header, run, safe_load)
from app.ui.tables import Col, col_datetime, col_text, data_table

CAN_EDIT = has_role("manager", "production")


def _simulate(recipe_id: int, qty: float):
    # Implemented in production_service (another module); imported lazily.
    from app.services import production_service

    return production_service.simulate_recipe(recipe_id, qty)


def recipe_editor(base: dict | None = None, product_id: int | None = None) -> None:
    """Form that creates a NEW version (RN38). ``base`` pre-fills with an existing recipe."""
    finished = lookup_service.products(("finished_good",))
    raw_options = lookup_service.products(("raw_material", "by_product"))
    by_products = lookup_service.products(("by_product",))
    inputs = lookup_service.products(("production_input",))
    if not finished or not raw_options:
        st.warning("Cadastre produtos acabados e a matéria-prima (leite cru) antes de criar fichas.")
        return
    fin_ids = [p["id"] for p in finished]
    fin_names = {p["id"]: f"{p['name']} ({p['unit']})" for p in finished}
    raw_ids = [p["id"] for p in raw_options]
    raw_names = {p["id"]: f"{p['name']} ({p['unit']})" for p in raw_options}
    bp_ids = [None] + [p["id"] for p in by_products]
    bp_names = {p["id"]: f"{p['name']} ({p['unit']})" for p in by_products}
    input_label = {p["id"]: f"{p['name']} ({p['unit']})" for p in inputs}
    label_to_input = {v: k for k, v in input_label.items()}

    b = base or {}
    pid = b.get("product_id", product_id)
    a, c = st.columns(2)
    product = a.selectbox("Produto fabricado *", fin_ids, format_func=fin_names.get,
                          index=fin_ids.index(pid) if pid in fin_ids else 0, disabled=bool(base))
    raw = c.selectbox("Matéria-prima *", raw_ids, format_func=raw_names.get,
                      index=raw_ids.index(b["raw_material_id"]) if b.get("raw_material_id") in raw_ids else 0,
                      help="Leite cru para a maioria dos produtos; soro para ricota e bebida láctea.")
    raw_unit = next(p["unit"] for p in raw_options if p["id"] == raw)
    prod_unit = next(p["unit"] for p in finished if p["id"] == product)
    a, c = st.columns(2)
    base_qty = a.number_input(f"Quantidade-base de matéria-prima ({raw_unit}) *", min_value=1.0, step=10.0,
                              value=float(b.get("base_quantity") or 100))
    yield_ = c.number_input(f"Rendimento esperado ({prod_unit} por base) *", min_value=0.001, step=0.5,
                            value=float(b.get("expected_yield") or 10))
    st.caption(f"Equivale a {fmt.num(base_qty / yield_, 2)} {raw_unit} de matéria-prima por {prod_unit} produzido.")
    a, c = st.columns(2)
    by_product = a.selectbox("Subproduto gerado", bp_ids,
                             index=bp_ids.index(b.get("by_product_id")) if b.get("by_product_id") in bp_ids else 0,
                             format_func=lambda i: "— nenhum —" if i is None else bp_names[i])
    by_qty = None
    if by_product:
        by_qty = c.number_input("Subproduto esperado por base", min_value=0.0, step=1.0,
                                value=float(b.get("expected_by_product") or 0))

    st.markdown(f"**Insumos por {fmt.num(base_qty, 0)} {raw_unit} de matéria-prima**")
    current_items = [{"Insumo": input_label.get(i["input_id"]), "Quantidade": float(i["quantity"])}
                     for i in b.get("items", []) if i["input_id"] in input_label]
    df = pd.DataFrame(current_items or [{"Insumo": None, "Quantidade": None}])
    edited = st.data_editor(
        df,
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        key=f"recipe_items_{product}",
        column_config={
            "Insumo": st.column_config.SelectboxColumn("Insumo", options=list(label_to_input.keys()), required=True),
            "Quantidade": st.column_config.NumberColumn("Quantidade", min_value=0.0001, step=0.01, format="%.4f",
                                                        required=True),
        },
    )
    notes = st.text_area("Modo de preparo / observações", value=b.get("notes") or "", height=80)
    st.info("Salvar cria uma **nova versão ativa** desta ficha; a versão atual é desativada. "
            "Ordens de produção antigas mantêm a versão que usaram.")
    if st.button("Salvar nova versão", type="primary", width="stretch"):
        items = []
        for _, row in edited.iterrows():
            if row.get("Insumo") and pd.notna(row.get("Quantidade")):
                items.append({"input_id": label_to_input[row["Insumo"]], "quantity": row["Quantidade"]})
        data = dict(product_id=product, raw_material_id=raw, base_quantity=base_qty, expected_yield=yield_,
                    by_product_id=by_product, expected_by_product=by_qty, notes=notes, items=items)
        run(recipe_service.create_recipe_version, data, success="Nova versão da ficha técnica salva.")


@st.dialog("Nova ficha técnica", width="large")
def new_dialog():
    recipe_editor()


@st.dialog("Nova versão da ficha técnica", width="large")
def version_dialog(recipe_id: int):
    base = safe_load(recipe_service.get_recipe, recipe_id)
    if base:
        st.caption(f"Partindo da versão {base['version']} de {base['product']}.")
        recipe_editor(base)


def header_actions():
    if CAN_EDIT and st.button("Nova ficha", type="primary", icon=":material/add:", width="stretch"):
        new_dialog()


page_header("Fichas técnicas", "Receitas por produto, rendimento esperado e custo estimado", "production",
            header_actions)

only_active = st.toggle("Mostrar só as versões ativas", value=True)
rows = safe_load(recipe_service.list_recipes, None, only_active, default=[])
if not rows:
    empty_state("Nenhuma ficha técnica cadastrada.", "menu_book")
    st.stop()

selected = data_table(
    rows,
    {
        "product": col_text("Produto", "large"),
        "version": Col("Versão", "custom", formatter=lambda r: f"v{r['version']}" + (" (ativa)" if r["active"] else "")),
        "raw_material": col_text("Matéria-prima"),
        "expected_yield": Col("Rendimento", "custom", formatter=lambda r:
                              f"{fmt.num(r['expected_yield'], 2)} {r['product_unit']} / "
                              f"{fmt.num(r['base_quantity'], 0)} {r['raw_material_unit']}"),
        "by_product": Col("Subproduto", "custom", formatter=lambda r:
                          f"{fmt.num(r['expected_by_product'], 1)} {r['by_product_unit']} de {r['by_product']}"
                          if r["by_product"] else "—"),
        "items_count": col_text("Insumos"),
        "orders_count": col_text("OPs"),
        "created_at": col_datetime("Criada em"),
    },
    key="recipes_table",
)
if selected is None:
    st.caption("Selecione uma ficha para ver os insumos, simular e criar nova versão.")
    st.stop()

recipe = safe_load(recipe_service.get_recipe, selected["id"])
if not recipe:
    st.stop()

with st.container(border=True):
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.markdown(f"#### {recipe['product']} · versão {recipe['version']}")
        badges(badge_html("Ativa", "success") if recipe["active"] else badge_html("Inativa", "neutral"))
    with right:
        b1, b2 = st.columns(2)
        if CAN_EDIT:
            if b1.button("Nova versão", icon=":material/edit_note:", width="stretch"):
                version_dialog(recipe["id"])
            if not recipe["active"] and b2.button("Ativar esta versão", icon=":material/check_circle:",
                                                  width="stretch"):
                run(recipe_service.activate_recipe, recipe["id"], success="Versão ativada.")

    tab_items, tab_sim = st.tabs(["Insumos", "Simulador"])
    with tab_items:
        detail_grid([
            ("Matéria-prima", f"{fmt.num(recipe['base_quantity'], 0)} {recipe['raw_material_unit']} de "
                              f"{recipe['raw_material']}"),
            ("Rendimento esperado", f"{fmt.num(recipe['expected_yield'], 2)} {recipe['product_unit']}"),
            ("Relação", f"{fmt.num(recipe['base_quantity'] / recipe['expected_yield'], 2)} "
                        f"{recipe['raw_material_unit']}/{recipe['product_unit']}"),
            ("Subproduto", f"{fmt.num(recipe['expected_by_product'], 1)} {recipe['by_product_unit']} de "
                           f"{recipe['by_product']}" if recipe["by_product"] else "—"),
        ], columns=4)
        items = recipe["items"]
        if items:
            est = sum(i["quantity"] * i["average_cost"] for i in items)
            data_table(
                items,
                {
                    "input": col_text("Insumo", "large"),
                    "quantity": Col("Quantidade por base", "custom",
                                    formatter=lambda r: f"{fmt.num(r['quantity'], 4)} {r['unit']}"),
                    "average_cost": Col("Custo médio", "custom",
                                        formatter=lambda r: fmt.brl(r["average_cost"]) + f"/{r['unit']}"),
                    "est": Col("Custo na base", "custom",
                               formatter=lambda r: fmt.brl(r["quantity"] * r["average_cost"])),
                },
                key="recipe_items_view",
                selectable=False,
            )
            st.caption(f"Custo dos insumos por base (sem a matéria-prima): {fmt.brl(est)}")
        else:
            st.caption("Esta ficha não usa insumos além da matéria-prima.")
        if recipe["notes"]:
            st.markdown(f"**Modo de preparo:** {recipe['notes']}")

    with tab_sim:
        qty = st.number_input(f"Simular com quantos {recipe['raw_material_unit']} de {recipe['raw_material']}?",
                              min_value=1.0, step=50.0, value=float(recipe["base_quantity"] * 5))
        sim = safe_load(_simulate, recipe["id"], qty)
        if sim:
            c1, c2, c3 = st.columns(3)
            c1.metric("Produção prevista", fmt.qty(sim["expected_qty"], recipe["product_unit"]))
            c2.metric("Custo estimado total", fmt.brl(sim["total_est_cost"]))
            c3.metric(f"Custo estimado por {recipe['product_unit']}", fmt.brl(sim["unit_est_cost"]))
            if sim.get("expected_by_product"):
                st.caption(f"Subproduto previsto: {fmt.qty(sim['expected_by_product'], recipe['by_product_unit'])} "
                           f"de {recipe['by_product']}")
            data_table(
                sim["items"],
                {
                    "name": col_text("Item", "large"),
                    "required": Col("Necessário", "custom", formatter=lambda r: fmt.qty(r["required"], r["unit"])),
                    "balance": Col("Saldo", "custom", formatter=lambda r: fmt.qty(r["balance"], r["unit"])),
                    "enough": Col("Situação", "custom", formatter=lambda r: "✅ suficiente" if r["enough"]
                                  else "❌ falta"),
                    "est_cost": Col("Custo estimado", "custom", formatter=lambda r: fmt.brl(r["est_cost"])),
                },
                key="recipe_sim",
                selectable=False,
            )
            missing = [i for i in sim["items"] if not i["enough"]]
            if missing:
                st.warning("Saldo insuficiente para: " + "; ".join(
                    f"{i['name']} (faltam {fmt.qty(i['required'] - i['balance'], i['unit'])})" for i in missing))
