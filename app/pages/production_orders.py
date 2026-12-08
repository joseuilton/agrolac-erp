"""T30 · Ordens de produção — Kanban (planned / in progress / completed today) + history."""

from __future__ import annotations

from datetime import timedelta

import streamlit as st

from app.core import fmt, settings
from app.core.auth import current_user, has_role
from app.core.labels import label, labeler, options
from app.reports.batch_label import batch_label_pdf
from app.services import lookup_service, production_service
from app.ui.components import (badges, detail_grid, empty_state, kpi_row, page_header, run, safe_load,
                               status_badge)
from app.ui.tables import (col_custom, col_date, col_money, col_pct, col_qty,
                           col_status, col_text, data_table)

CAN_EDIT = has_role("manager", "production")
_user = current_user()
IS_ADMIN = _user is not None and _user.role == "admin"
TODAY = fmt.today()


# --------------------------------------------------------------------------- helpers
def simulation_table(sim: dict, key: str) -> None:
    data_table(
        sim["items"],
        {
            "name": col_text("Item"),
            "required": col_qty("Necessário"),
            "balance": col_qty("Saldo disponível"),
            "enough": col_custom("Situação", lambda r: "✅ disponível" if r["enough"] else "❌ falta"),
            "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"])),
            "est_cost": col_money("Custo estimado"),
        },
        key=key,
        selectable=False,
    )


def simulation_summary(sim: dict) -> None:
    unit = sim["product_unit"]
    items = [
        {"label": "Previsto", "value": fmt.qty(sim["expected_qty"], unit)},
        {"label": "Custo estimado", "value": fmt.brl(sim["total_est_cost"])},
        {"label": f"Custo por {unit}", "value": fmt.brl(sim["unit_est_cost"])},
    ]
    if sim["expected_by_product"] is not None:
        items.insert(1, {"label": sim["by_product_name"] or "Subproduto",
                         "value": fmt.qty(sim["expected_by_product"], sim["by_product_unit"])})
    kpi_row(items)


def label_downloads(po_id: int, key_prefix: str) -> None:
    order = safe_load(production_service.get_order, po_id)
    if not order or not order["batches"]:
        st.caption("Nenhum lote gerado.")
        return
    for b in order["batches"]:
        data = dict(b)
        data["po_code"] = order["code"]
        try:
            pdf = batch_label_pdf(data)
        except Exception:  # noqa: BLE001
            st.warning(f"Não foi possível gerar a etiqueta do lote {b['code']}.")
            continue
        st.download_button(
            f"Etiqueta {b['code']}", pdf, file_name=f"etiqueta-{b['code']}.pdf", mime="application/pdf",
            icon=":material/qr_code_2:", key=f"{key_prefix}_label_{b['batch_id']}", width="stretch",
        )


# --------------------------------------------------------------------------- dialogs
@st.dialog("Nova ordem de produção", width="large")
def new_order_dialog():
    products = lookup_service.products(("finished_good",))
    names = {p["id"]: p["name"] for p in products}
    product_id = st.selectbox("Produto *", list(names), format_func=lambda i: names[i], index=None,
                              placeholder="Escolha o produto a fabricar")
    if product_id is None:
        st.caption("Escolha um produto para ver a ficha técnica e simular a produção.")
        return
    recipe = safe_load(production_service.active_recipe, product_id)
    if not recipe:
        st.warning("Este produto não tem ficha técnica ativa. Cadastre-a em Produção › Fichas técnicas.")
        return
    st.caption(
        f"Ficha técnica v{recipe['version']} · {fmt.num(recipe['base_quantity'], 0)} {recipe['raw_material_unit']} "
        f"de {recipe['raw_material_name']} → {fmt.qty(recipe['expected_yield'], recipe['product_unit'])}"
    )
    c1, c2 = st.columns(2)
    qty = c1.number_input(f"{recipe['raw_material_name']} ({recipe['raw_material_unit']}) *", min_value=0.0,
                          step=10.0, value=float(recipe["base_quantity"]))
    planned = c2.date_input("Data planejada *", value=TODAY, min_value=TODAY - timedelta(days=30),
                            max_value=TODAY + timedelta(days=30), format="DD/MM/YYYY")
    notes = st.text_input("Observação", placeholder="Ex.: pedido do Supermercado Arco Verde")
    if qty > 0:
        sim = safe_load(production_service.simulate_recipe, recipe["id"], qty)
        if sim:
            simulation_summary(sim)
            simulation_table(sim, "new_po_sim")
            if not sim["all_enough"]:
                st.warning("Hoje não há saldo de todos os itens. A OP pode ser planejada, mas só poderá ser "
                           "iniciada quando houver estoque.")
    if st.button("Criar OP", type="primary", width="stretch", disabled=qty <= 0, icon=":material/add:"):
        run(production_service.create_order, product_id, qty, planned, notes or None,
            success=lambda r: f"OP {r['code']} criada." + (f" {r['warnings'][0]}" if r["warnings"] else ""))


@st.dialog("Editar ordem planejada")
def edit_dialog(po: dict):
    st.markdown(f"**{po['code']}** · {po['product_name']}")
    qty = st.number_input(f"{po['raw_material_name']} ({po['raw_material_unit']}) *", min_value=0.0, step=10.0,
                          value=float(po["raw_material_qty"]))
    planned = st.date_input("Data planejada *", value=po["planned_date"], min_value=TODAY - timedelta(days=30),
                            max_value=TODAY + timedelta(days=30), format="DD/MM/YYYY")
    notes = st.text_input("Observação", value=po.get("notes") or "")
    if st.button("Salvar", type="primary", width="stretch"):
        run(production_service.update_order, po["id"], qty, planned, notes or None, success="OP atualizada.")


@st.dialog("Iniciar produção", width="large")
def start_dialog(po: dict):
    st.markdown(f"**{po['code']}** · {po['product_name']} · "
                f"{fmt.qty(po['raw_material_qty'], po['raw_material_unit'])} de {po['raw_material_name']}")
    sim = safe_load(production_service.simulate_recipe, po["recipe_id"], po["raw_material_qty"])
    if not sim:
        return
    st.markdown("**Itens que serão baixados do estoque agora:**")
    simulation_table(sim, f"start_sim_{po['id']}")
    if not sim["all_enough"]:
        st.error("Não há saldo suficiente de todos os itens (RN13). Registre uma compra/recepção ou ajuste a OP.")
    st.caption("Itens com lote (ex.: soro) são consumidos pelo lote que vence primeiro (FEFO).")
    if st.button("Iniciar produção", type="primary", width="stretch", disabled=not sim["all_enough"],
                 icon=":material/play_arrow:"):
        run(production_service.start_order, po["id"], success=f"{po['code']} em produção. Insumos baixados.")


@st.dialog("Concluir produção", width="large")
def complete_dialog(po: dict):
    unit = po["product_unit"]
    st.markdown(f"**{po['code']}** · {po['product_name']} · previsto "
                f"**{fmt.qty(po['expected_qty'], unit)}**")
    produced = st.number_input(f"Quantidade produzida ({unit}) *", min_value=0.0,
                               step=0.5 if unit == "kg" else 1.0, value=float(po["expected_qty"]),
                               format="%.3f" if unit == "kg" else "%.0f" if unit == "un" else "%.1f")
    by_qty = None
    if po.get("by_product_name"):
        by_qty = st.number_input(f"{po['by_product_name']} obtido ({po['by_product_unit']})", min_value=0.0,
                                 step=5.0, value=0.0,
                                 help="O subproduto entra no estoque como um lote próprio, com custo zero.")
    max_dev = safe_load(settings.get_decimal, "production.max_yield_deviation_pct", "15", default=15)
    reason = None
    if produced > 0:
        expected = float(po["expected_qty"])
        deviation = abs(produced - expected) / expected * 100 if expected else 0
        ratio = float(po["raw_material_qty"]) / produced
        exp_ratio = float(po["expected_ratio"])
        ok = deviation <= float(max_dev)
        st.markdown(
            f"Rendimento: **{fmt.num(ratio, 2)} {po['raw_material_unit']}/{unit}** "
            f"(previsto {fmt.num(exp_ratio, 2)}) · desvio **{fmt.num(deviation, 1)}%** "
            + ("✅" if ok else f"⚠️ acima do limite de {fmt.num(max_dev, 0)}%")
        )
        if not ok:
            reason = st.text_area("Justificativa do desvio *",
                                  placeholder="Ex.: leite com baixo teor de sólidos, perda na prensagem…")
    disabled = produced <= 0 or (reason is not None and not reason.strip())
    if st.button("Concluir e gerar lote", type="primary", width="stretch", disabled=disabled,
                 icon=":material/check_circle:"):
        st.session_state["last_completed_po"] = po["id"]
        ok, _ = run(production_service.complete_order, po["id"], produced, by_qty, reason,
                    success=lambda r: f"Lote {r['batch_code']} gerado.")
        if not ok:
            st.session_state.pop("last_completed_po", None)


@st.dialog("Cancelar ordem de produção")
def cancel_dialog(po: dict):
    st.markdown(f"**{po['code']}** · {po['product_name']} · {label('production_order.status', po['status'])}")
    return_inputs = False
    if po["status"] == "in_progress":
        st.warning("Os insumos já foram consumidos. Ao cancelar, eles serão tratados como **perda de produção**.")
        if IS_ADMIN:
            return_inputs = st.checkbox("Devolver os insumos ao estoque (somente se foi erro de digitação)")
    reason = st.text_area("Motivo *")
    if st.button("Confirmar cancelamento", type="primary", width="stretch", disabled=not reason.strip()):
        run(production_service.cancel_order, po["id"], reason.strip(), return_inputs, success="OP cancelada.")


# --------------------------------------------------------------------------- cards
def order_card(po: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{po['code']}** · {po['product_name']}")
        unit = po["product_unit"]
        if po["status"] == "completed":
            dev = po["deviation_pct"]
            st.markdown(
                f"<span class='al-muted'>{fmt.qty(po['raw_material_qty'], po['raw_material_unit'])} → "
                f"<b>{fmt.qty(po['produced_qty'], unit)}</b> · desvio {fmt.pct(dev)} · "
                f"{fmt.brl(po['unit_cost'])}/{unit}</span>",
                unsafe_allow_html=True,
            )
            if st.button("Etiquetas", key=f"lbl_{po['id']}", icon=":material/qr_code_2:", width="stretch"):
                st.session_state["label_po"] = None if st.session_state.get("label_po") == po["id"] else po["id"]
                st.rerun()
            if st.session_state.get("label_po") == po["id"]:
                label_downloads(po["id"], f"card_{po['id']}")
            return
        st.markdown(
            f"<span class='al-muted'>{fmt.qty(po['raw_material_qty'], po['raw_material_unit'])} de "
            f"{po['raw_material_name']} → previsto {fmt.qty(po['expected_qty'], unit)}</span>",
            unsafe_allow_html=True,
        )
        if po["status"] == "planned":
            st.caption(f"Planejada para {fmt.date_br(po['planned_date'])} ({fmt.relative_date(po['planned_date'])})")
        else:
            st.caption(f"Iniciada em {fmt.datetime_br(po['started_at'])}")
        if po.get("notes"):
            st.caption(po["notes"])
        if not CAN_EDIT:
            return
        b1, b2, b3 = st.columns(3)
        if po["status"] == "planned":
            if b1.button("Iniciar", key=f"start_{po['id']}", type="primary", width="stretch"):
                start_dialog(po)
            if b2.button("Editar", key=f"edit_{po['id']}", width="stretch"):
                edit_dialog(po)
        else:
            if b1.button("Concluir", key=f"done_{po['id']}", type="primary", width="stretch"):
                complete_dialog(po)
        if b3.button("Cancelar", key=f"cancel_{po['id']}", width="stretch"):
            cancel_dialog(po)


# --------------------------------------------------------------------------- page
def header_actions():
    if CAN_EDIT and st.button("Nova OP", type="primary", icon=":material/add:", width="stretch"):
        new_order_dialog()


page_header("Ordens de produção", "Planejamento, consumo de insumos e geração de lotes", "production",
            header_actions)

last = st.session_state.get("last_completed_po")
if last:
    with st.container(border=True):
        c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.success("Produção concluída. Imprima as etiquetas dos lotes gerados:")
        if c2.button("Fechar", key="close_last"):
            st.session_state.pop("last_completed_po", None)
            st.rerun()
        label_downloads(last, "last")

tab_board, tab_history = st.tabs(["Quadro", "Histórico"])

with tab_board:
    planned = safe_load(production_service.list_orders, ["planned"], default=[])
    running = safe_load(production_service.list_orders, ["in_progress"], default=[])
    done = safe_load(production_service.list_orders, ["completed"], completed_on=TODAY, default=[])
    kpi_row([
        {"label": "Planejadas", "value": str(len(planned))},
        {"label": "Em produção", "value": str(len(running)), "tone": "info" if running else None},
        {"label": "Concluídas hoje", "value": str(len(done)), "tone": "success" if done else None},
        {"label": "Custo produzido hoje", "value": fmt.brl(sum(p["total_cost"] or 0 for p in done))},
    ])
    st.write("")
    cols = st.columns(3)
    for col, title, items, empty in (
        (cols[0], "Planejadas", sorted(planned, key=lambda p: (p["planned_date"], p["id"])),
         "Nenhuma OP planejada."),
        (cols[1], "Em produção", running, "Nenhuma ordem em produção agora."),
        (cols[2], "Concluídas hoje", done, "Nada concluído hoje ainda."),
    ):
        with col:
            st.markdown(f"##### {title} · {len(items)}")
            if not items:
                empty_state(empty, "factory")
            for po in items:
                order_card(po)

with tab_history:
    f1, f2, f3 = st.columns([2, 2, 2])
    with f1:
        start = st.date_input("De", value=TODAY - timedelta(days=60), format="DD/MM/YYYY", key="h_start")
    with f2:
        end = st.date_input("Até", value=TODAY + timedelta(days=30), format="DD/MM/YYYY", key="h_end")
    products = lookup_service.products(("finished_good",))
    pnames = {p["id"]: p["name"] for p in products}
    product_id = f3.selectbox("Produto", [None] + list(pnames), key="h_prod",
                              format_func=lambda i: "Todos os produtos" if i is None else pnames[i])
    statuses = st.pills("Situação", options("production_order.status"), selection_mode="multi",
                        format_func=labeler("production_order.status"), key="h_status")
    rows = safe_load(production_service.list_orders, statuses or None, product_id, start, end, default=[])
    if not rows:
        empty_state("Nenhuma ordem de produção no período.", "factory")
    else:
        selected = data_table(
            rows,
            {
                "code": col_text("OP"),
                "product_name": col_text("Produto", "medium"),
                "planned_date": col_date("Planejada"),
                "raw_material_qty": col_qty("Matéria-prima", "raw_material_unit"),
                "expected_qty": col_qty("Previsto", "product_unit"),
                "produced_qty": col_qty("Produzido", "product_unit"),
                "deviation_pct": col_pct("Desvio"),
                "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"]) if r["unit_cost"] else "—"),
                "status": col_status("Situação", "production_order.status"),
            },
            key="po_history",
        )
        if selected:
            po = safe_load(production_service.get_order, selected["id"])
            if po:
                with st.container(border=True):
                    st.markdown(f"#### {po['code']} · {po['product_name']}")
                    badges(status_badge("production_order.status", po["status"]))
                    detail_grid([
                        ("Ficha técnica", f"v{po['recipe_version']}"),
                        ("Planejada", fmt.date_br(po["planned_date"])),
                        ("Iniciada", fmt.datetime_br(po["started_at"])),
                        ("Concluída", fmt.datetime_br(po["completed_at"])),
                        ("Rendimento real",
                         f"{fmt.num(po['actual_yield'], 2)} {po['raw_material_unit']}/{po['product_unit']}"
                         if po["actual_yield"] else "—"),
                        ("Rendimento previsto",
                         f"{fmt.num(po['expected_ratio'], 2)} {po['raw_material_unit']}/{po['product_unit']}"),
                        ("Custo total", fmt.brl(po["total_cost"])),
                        ("Subproduto", fmt.qty(po["by_product_qty"], po["by_product_unit"])
                         if po["by_product_qty"] is not None else "—"),
                        ("Justificativa", po["deviation_reason"] or po["cancel_reason"] or "—"),
                    ])
                    if po["consumptions"]:
                        st.markdown("**Consumo de insumos**")
                        data_table(po["consumptions"], {
                            "product_name": col_text("Item"),
                            "batch_code": col_text("Lote"),
                            "consumed_qty": col_qty("Consumido"),
                            "unit_cost": col_custom("Custo unit.", lambda r: fmt.brl(r["unit_cost"])),
                            "total_cost": col_money("Custo"),
                        }, key=f"cons_{po['id']}", selectable=False)
                    if po["batches"]:
                        st.markdown("**Lotes gerados**")
                        data_table(po["batches"], {
                            "code": col_text("Lote"),
                            "product": col_text("Produto"),
                            "initial_qty": col_qty("Produzido"),
                            "balance": col_qty("Saldo"),
                            "expires_on": col_date("Validade"),
                            "status": col_status("Situação", "batch.status"),
                        }, key=f"batches_{po['id']}", selectable=False)
                        label_downloads(po["id"], f"hist_{po['id']}")
