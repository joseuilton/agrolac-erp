"""T83 · Frota e rotas — tabs Veículos / Motoristas / Rotas."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import labeler, options
from app.core.validation import format_document
from app.services import fleet_service
from app.ui.components import empty_state, page_header, run, safe_load
from app.ui.tables import Col, col_bool, col_status, col_text, data_table

CAN_EDIT = has_role("manager")


def _active_filter(key: str):
    return st.selectbox("Situação", [True, False, None], key=key, label_visibility="collapsed",
                        format_func=lambda v: {True: "Ativos", False: "Inativos", None: "Todos"}[v])


def _row_actions(row: dict, edit_fn, remove_fn, reactivate_fn, entity: str, key: str) -> None:
    if not CAN_EDIT:
        return
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("Editar", icon=":material/edit:", key=f"edit_{key}", width="stretch"):
        edit_fn(row)
    if row["active"]:
        if b2.button("Remover", icon=":material/delete:", key=f"rm_{key}", width="stretch",
                     help="Exclui se nunca foi usado; senão inativa."):
            run(remove_fn, row["id"], success=lambda r: f"{entity} excluído." if r == "deleted"
                else f"{entity} com histórico: foi inativado.")
    elif b2.button("Reativar", icon=":material/restart_alt:", key=f"re_{key}", width="stretch"):
        run(reactivate_fn, row["id"], success=f"{entity} reativado.")


# ------------------------------------------------------------------ vehicle
def vehicle_form(current: dict | None = None) -> None:
    v = current or {}
    usages = options("vehicle.usage_type")
    usage = st.selectbox("Uso *", usages, format_func=labeler("vehicle.usage_type"),
                         index=usages.index(v.get("usage_type", "delivery")), key="veh_usage")
    with st.form("vehicle_form", border=False):
        a, b = st.columns([1, 2])
        plate = a.text_input("Placa *", value=v.get("plate", ""), max_chars=8, help="AAA9999 ou Mercosul AAA9A99")
        description = b.text_input("Descrição *", value=v.get("description", ""),
                                   placeholder="Ex.: Furgão refrigerado 1.200 kg")
        a, b = st.columns(2)
        liters = kg = None
        if usage in ("collection", "mixed"):
            liters = a.number_input("Capacidade do tanque (L) *", min_value=1.0, step=100.0,
                                    value=float(v.get("capacity_liters") or 1000))
        if usage in ("delivery", "mixed"):
            kg = b.number_input("Capacidade de carga (kg) *", min_value=1.0, step=50.0,
                                value=float(v.get("capacity_kg") or 500))
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(plate=plate, description=description, usage_type=usage, capacity_liters=liters, capacity_kg=kg)
        if current:
            run(fleet_service.update_vehicle, current["id"], data, success="Veículo atualizado.")
        else:
            run(fleet_service.create_vehicle, data, success="Veículo cadastrado.")


@st.dialog("Veículo", width="large")
def vehicle_dialog(current: dict | None = None):
    vehicle_form(current)


# ------------------------------------------------------------------ driver
def driver_form(current: dict | None = None) -> None:
    d = current or {}
    with st.form("driver_form", border=False):
        name = st.text_input("Nome *", value=d.get("name", ""))
        a, b, c = st.columns(3)
        tax_id = a.text_input("CPF *", value=format_document(d.get("tax_id")))
        license_number = b.text_input("CNH *", value=d.get("license_number", ""))
        phone = c.text_input("Telefone", value=d.get("phone") or "")
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(name=name, tax_id=tax_id, license_number=license_number, phone=phone)
        if current:
            run(fleet_service.update_driver, current["id"], data, success="Motorista atualizado.")
        else:
            run(fleet_service.create_driver, data, success="Motorista cadastrado.")


@st.dialog("Motorista", width="large")
def driver_dialog(current: dict | None = None):
    driver_form(current)


# ------------------------------------------------------------------ route
def route_form(current: dict | None = None) -> None:
    r = current or {}
    with st.form("route_form", border=False):
        a, b = st.columns([2, 1])
        name = a.text_input("Nome *", value=r.get("name", ""), placeholder="Ex.: Linha Norte, Entrega Arcoverde")
        types = options("route.type")
        type_ = b.selectbox("Tipo *", types, format_func=labeler("route.type"),
                            index=types.index(r.get("type", "delivery")))
        description = st.text_area("Cidades / ordem das paradas", value=r.get("description") or "", height=80)
        submitted = st.form_submit_button("Salvar", type="primary", width="stretch")
    if submitted:
        data = dict(name=name, type=type_, description=description)
        if current:
            run(fleet_service.update_route, current["id"], data, success="Rota atualizada.")
        else:
            run(fleet_service.create_route, data, success="Rota cadastrada.")


@st.dialog("Rota", width="large")
def route_dialog(current: dict | None = None):
    route_form(current)


page_header("Frota e rotas", "Veículos, motoristas e rotas de coleta e entrega", "master")

tab_v, tab_d, tab_r = st.tabs(["Veículos", "Motoristas", "Rotas"])

with tab_v:
    c1, c2 = st.columns([4, 1.2])
    with c2:
        act = _active_filter("veh_active")
    if CAN_EDIT and c1.button("Novo veículo", type="primary", icon=":material/add:"):
        vehicle_dialog()
    rows = safe_load(fleet_service.list_vehicles, act, default=[])
    if not rows:
        empty_state("Nenhum veículo cadastrado.", "local_shipping")
    else:
        sel = data_table(rows, {
            "plate": col_text("Placa"),
            "description": col_text("Descrição", "large"),
            "usage_type": col_status("Uso", "vehicle.usage_type"),
            "capacity_liters": Col("Tanque", "custom", formatter=lambda r: fmt.qty(r["capacity_liters"], "L")
                                   if r["capacity_liters"] else "—"),
            "capacity_kg": Col("Carga", "custom", formatter=lambda r: fmt.qty(r["capacity_kg"], "kg", 0)
                               if r["capacity_kg"] else "—"),
            "trips_count": col_text("Viagens"),
            "active": col_bool("Ativo"),
        }, key="vehicles_table")
        if sel:
            _row_actions(sel, vehicle_dialog, fleet_service.remove_vehicle, fleet_service.reactivate_vehicle,
                         "Veículo", f"veh_{sel['id']}")

with tab_d:
    c1, c2 = st.columns([4, 1.2])
    with c2:
        act = _active_filter("drv_active")
    if CAN_EDIT and c1.button("Novo motorista", type="primary", icon=":material/add:"):
        driver_dialog()
    rows = safe_load(fleet_service.list_drivers, act, default=[])
    if not rows:
        empty_state("Nenhum motorista cadastrado.", "badge")
    else:
        sel = data_table(rows, {
            "name": col_text("Nome", "large"),
            "tax_id": Col("CPF", "custom", formatter=lambda r: format_document(r["tax_id"])),
            "license_number": col_text("CNH"),
            "phone": col_text("Telefone"),
            "trips_count": col_text("Viagens"),
            "active": col_bool("Ativo"),
        }, key="drivers_table")
        if sel:
            _row_actions(sel, driver_dialog, fleet_service.remove_driver, fleet_service.reactivate_driver,
                         "Motorista", f"drv_{sel['id']}")

with tab_r:
    c1, c2, c3 = st.columns([3, 1.5, 1.2])
    type_filter = c2.selectbox("Tipo", [None] + options("route.type"), label_visibility="collapsed",
                               format_func=lambda v: "Todos os tipos" if v is None else labeler("route.type")(v))
    with c3:
        act = _active_filter("rt_active")
    if CAN_EDIT and c1.button("Nova rota", type="primary", icon=":material/add:"):
        route_dialog()
    rows = safe_load(fleet_service.list_routes, type_filter, act, default=[])
    if not rows:
        empty_state("Nenhuma rota cadastrada.", "route")
    else:
        sel = data_table(rows, {
            "name": col_text("Nome", "large"),
            "type": col_status("Tipo", "route.type"),
            "description": col_text("Cidades / paradas", "large"),
            "customers_count": col_text("Clientes"),
            "suppliers_count": col_text("Produtores"),
            "trips_count": col_text("Viagens"),
            "active": col_bool("Ativa"),
        }, key="routes_table")
        if sel:
            _row_actions(sel, route_dialog, fleet_service.remove_route, fleet_service.reactivate_route,
                         "Rota", f"rt_{sel['id']}")
