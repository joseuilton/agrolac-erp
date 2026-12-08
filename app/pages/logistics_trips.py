"""T60 · Viagens — milk collection and delivery trips (planning, load, route, completion)."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.reports.packing_list import packing_list_pdf
from app.services import lookup_service, trip_service
from app.ui.components import (badges, capacity_bar, confirm_dialog, detail_grid, empty_state, page_header,
                               page_link, period_filter, run, safe_load, status_badge, stepper)
from app.ui.tables import col_date, col_datetime, col_number, col_status, col_text, data_table

RETURNS_PAGE = "app/pages/sales_returns.py"
STEPS = ["Planejada", "Em rota", "Concluída"]
STEP_INDEX = {"planned": 0, "in_transit": 1, "completed": 2}

ALLOWED_TYPES = [t for t in options("trip.type")
                 if has_role("manager") or (t == "collection" and has_role("production"))
                 or (t == "delivery" and has_role("sales"))]


# --------------------------------------------------------------------------- dialogs
@st.dialog("Nova viagem", width="large")
def new_trip_dialog():
    if not ALLOWED_TYPES:
        st.warning("Seu perfil não cria viagens.")
        return
    a, b = st.columns(2)
    type_ = a.radio("Tipo *", ALLOWED_TYPES, format_func=labeler("trip.type"), horizontal=True)
    trip_date = b.date_input("Data *", value=fmt.today(), format="DD/MM/YYYY")
    routes = lookup_service.routes(type_)
    vehicles = lookup_service.vehicles(type_)
    drivers = lookup_service.drivers()
    if not routes or not vehicles or not drivers:
        st.warning("Cadastre rota, veículo e motorista compatíveis em Cadastros › Frota e rotas.")
        return
    route_names = {r["id"]: r["name"] for r in routes}
    veh = {v["id"]: v for v in vehicles}
    route_id = st.selectbox("Rota *", list(route_names), format_func=lambda i: route_names[i])

    def _veh_label(i):
        v = veh[i]
        cap = f"{fmt.num(v['capacity_kg'], 0)} kg" if type_ == "delivery" else f"{fmt.num(v['capacity_liters'], 0)} L"
        return f"{v['plate']} · {v['description']} · {cap}"

    vehicle_id = st.selectbox("Veículo *", list(veh), format_func=_veh_label)
    drv = {d["id"]: d["name"] for d in drivers}
    driver_id = st.selectbox("Motorista *", list(drv), format_func=lambda i: drv[i])
    start_km = st.number_input("Km inicial (opcional)", min_value=0.0, value=None, step=1.0)
    if st.button("Criar viagem", type="primary", width="stretch"):
        run(trip_service.create_trip, type_, trip_date, route_id, vehicle_id, driver_id, start_km,
            success=lambda r: f"Viagem {r['number']} criada.")


@st.dialog("Iniciar viagem")
def start_dialog(trip: dict):
    st.markdown(f"**{trip['number']}** · {trip['route_name']} · {trip['plate']}")
    km = st.number_input("Km inicial *", min_value=0.0, value=float(trip["start_km"] or 0), step=1.0)
    if st.button("Sair para a rota", type="primary", width="stretch", icon=":material/local_shipping:"):
        run(trip_service.start_trip, trip["id"], km, success=f"Viagem {trip['number']} em rota.")


@st.dialog("Concluir viagem")
def complete_dialog(trip: dict):
    st.markdown(f"**{trip['number']}** · km inicial {fmt.num(trip['start_km'], 1)}")
    end_km = st.number_input("Km final *", min_value=float(trip["start_km"] or 0), value=float(trip["start_km"] or 0),
                             step=1.0)
    a, b = st.columns(2)
    fuel = a.number_input("Combustível (R$)", min_value=0.0, step=10.0)
    other = b.number_input("Outras despesas (R$)", min_value=0.0, step=10.0, help="Diárias, pedágio etc.")
    notes = st.text_input("Observação")
    km = end_km - float(trip["start_km"] or 0)
    st.caption(f"{fmt.num(km, 1)} km rodados · custo {fmt.brl(fuel + other)}"
               + (f" · {fmt.brl((fuel + other) / km)}/km" if km > 0 else ""))
    if fuel + other > 0:
        st.caption("Será gerada uma conta a pagar na categoria Combustível e fretes.")
    if st.button("Concluir", type="primary", width="stretch", icon=":material/flag:"):
        run(trip_service.complete_trip, trip["id"], end_km, fuel, other, notes or None,
            success=f"Viagem {trip['number']} concluída.")


# --------------------------------------------------------------------------- trip card
def packing_list_button(trip: dict, scope: str = "card") -> None:
    key = f"pl_{scope}_{trip['id']}"
    if st.button("Romaneio PDF", key=f"gen_{key}", icon=":material/picture_as_pdf:"):
        st.session_state[key] = True
    if st.session_state.get(key):
        pdf = safe_load(packing_list_pdf, trip["id"])
        if pdf:
            st.download_button("Baixar romaneio", pdf, file_name=f"{trip['number']}.pdf", mime="application/pdf",
                               key=f"dl_{key}", icon=":material/download:")


def load_builder(trip: dict) -> None:
    capacity_bar(float(trip["load_kg"]), float(trip["capacity_kg"]) if trip["capacity_kg"] else None, "kg")
    for s in trip["sales"]:
        a, b = st.columns([6, 1], vertical_alignment="center")
        a.markdown(f"**{s['number']}** · {s['customer']} ({s['city']}) · {fmt.num(s['weight_kg'], 1)} kg  \n"
                   f"<span class='al-muted'>{s['items_summary'] or ''}</span>", unsafe_allow_html=True)
        if b.button(":material/remove_circle:", key=f"rm_{trip['id']}_{s['id']}", help="Tirar da carga"):
            run(trip_service.remove_sale, trip["id"], s["id"], success=f"{s['number']} retirado da carga.")
    pending = safe_load(trip_service.pending_deliveries, trip["route_id"], default=[])
    if not pending:
        st.caption("Nenhum pedido faturado aguardando entrega.")
        return
    names = {p["id"]: (("★ " if p["same_route"] else "") +
                       f"{p['number']} · {p['customer']} ({p['city']}) · {fmt.num(p['weight_kg'], 1)} kg")
             for p in pending}
    chosen = st.multiselect("Adicionar pedidos (★ = mesma rota)", list(names), format_func=lambda i: names[i],
                            key=f"add_{trip['id']}")
    if chosen:
        extra = sum(float(p["weight_kg"]) for p in pending if p["id"] in chosen)
        st.caption(f"Carga após adicionar: {fmt.num(float(trip['load_kg']) + extra, 1)} kg")
    if st.button("Adicionar à carga", key=f"addbtn_{trip['id']}", disabled=not chosen, icon=":material/add:"):
        run(trip_service.add_sales, trip["id"], chosen, success=f"{len(chosen)} pedido(s) adicionados.")


def in_transit_deliveries(trip: dict) -> None:
    for s in trip["sales"]:
        with st.container(border=True):
            a, b, c = st.columns([5, 1.3, 1.3], vertical_alignment="center")
            a.markdown(f"**{s['customer']}** · {s['number']} · {fmt.brl(s['total'])}  \n"
                       f"<span class='al-muted'>{s['address'] or '—'} · {s['city']} · {s['phone'] or ''}</span>",
                       unsafe_allow_html=True)
            if s["delivery_status"] == "in_transit":
                if b.button("Entregue", key=f"dlv_{s['id']}", type="primary", icon=":material/check:",
                            width="stretch"):
                    run(trip_service.confirm_delivery, s["id"], success=f"{s['number']} entregue.")
                page_link(RETURNS_PAGE, "Devolução", ":material/undo:", container=c,
                          query_params={"venda": s["number"]})
            else:
                b.markdown(status_badge("sale.delivery_status", s["delivery_status"]), unsafe_allow_html=True)


def trip_card(trip_row: dict) -> None:
    trip = safe_load(trip_service.get_trip, trip_row["id"])
    if not trip:
        return
    with st.container(border=True):
        a, b = st.columns([3, 2], vertical_alignment="center")
        with a:
            st.markdown(f"#### {trip['number']} · {trip['route_name']}")
            st.caption(f"{fmt.date_br(trip['trip_date'])} · {trip['plate']} {trip['vehicle_description']} · "
                       f"{trip['driver_name']}")
        with b:
            if trip["status"] in STEP_INDEX:
                stepper(STEPS, STEP_INDEX[trip["status"]])
            else:
                badges(status_badge("trip.status", trip["status"]))

        if trip["type"] == "delivery":
            if trip["status"] == "planned":
                load_builder(trip)
            elif trip["status"] == "in_transit":
                in_transit_deliveries(trip)
        else:
            receipts = trip["milk_receipts"]
            capacity_bar(float(trip["load_liters"]), float(trip["capacity_liters"]) if trip["capacity_liters"] else None,
                         "L")
            if receipts:
                data_table(receipts, {
                    "received_at": col_datetime("Hora"), "supplier": col_text("Produtor", "large"),
                    "liters": col_number("Litros", 1), "status": col_status("Situação", "milk_receipt.status"),
                }, key=f"receipts_{trip['id']}", selectable=False)
            else:
                st.caption("As entradas de leite desta coleta são lançadas em Compras › Recepção de leite.")

        c1, c2, c3 = st.columns(3)
        if trip["status"] == "planned":
            if c1.button("Iniciar", key=f"start_{trip['id']}", type="primary", icon=":material/play_arrow:",
                         width="stretch"):
                start_dialog(trip)
            if c2.button("Cancelar", key=f"cancel_{trip['id']}", icon=":material/cancel:", width="stretch"):
                confirm_dialog(f"Cancelar {trip['number']}",
                               [f"liberar {len(trip['sales'])} pedido(s) para outra viagem"] if trip["sales"] else [],
                               lambda reason: trip_service.cancel_trip(trip["id"], reason),
                               success=f"Viagem {trip['number']} cancelada.")
        elif trip["status"] == "in_transit":
            pending = [s for s in trip["sales"] if s["delivery_status"] == "in_transit"]
            if c1.button("Concluir viagem", key=f"done_{trip['id']}", type="primary", icon=":material/flag:",
                         width="stretch", disabled=bool(pending),
                         help="Confirme ou devolva todas as entregas antes." if pending else None):
                complete_dialog(trip)
        with c3:
            packing_list_button(trip)


def open_trips_tab(type_: str) -> None:
    trips = safe_load(trip_service.list_trips, None, None, type_, ["planned", "in_transit"], default=[])
    if not trips:
        empty_state("Nenhuma viagem planejada ou em rota.", "local_shipping")
        return
    for t in sorted(trips, key=lambda x: (x["trip_date"], x["id"])):
        trip_card(t)


# --------------------------------------------------------------------------- page
def header_actions():
    if ALLOWED_TYPES and st.button("Nova viagem", type="primary", icon=":material/add:", width="stretch"):
        new_trip_dialog()


page_header("Viagens", "Coletas de leite e entregas aos clientes", "logistics", header_actions)

tab_del, tab_col, tab_hist = st.tabs(["Entregas", "Coletas", "Histórico"])
with tab_del:
    open_trips_tab("delivery")
with tab_col:
    open_trips_tab("collection")
with tab_hist:
    a, b = st.columns([2, 1])
    with a:
        start, end = period_filter("trips_period", 30)
    type_f = b.selectbox("Tipo", [None] + options("trip.type"),
                         format_func=lambda v: "Todos" if v is None else label("trip.type", v))
    history = safe_load(trip_service.list_trips, start, end, type_f, None, default=[])
    if not history:
        empty_state("Nenhuma viagem no período.", "route")
    else:
        for h in history:
            h["km"] = (h["end_km"] - h["start_km"]) if h["end_km"] is not None and h["start_km"] is not None else None
            h["cost"] = (h["fuel_cost"] or 0) + (h["other_expenses"] or 0)
        sel = data_table(history, {
            "number": col_text("Nº"), "trip_date": col_date("Data"), "type": col_status("Tipo", "trip.type"),
            "route_name": col_text("Rota"), "plate": col_text("Veículo"), "driver_name": col_text("Motorista"),
            "km": col_number("Km", 1), "cost": col_number("Custo (R$)", 2),
            "status": col_status("Situação", "trip.status"),
        }, key="trips_history")
        if sel:
            detail = safe_load(trip_service.get_trip, sel["id"])
            if detail:
                with st.container(border=True):
                    st.markdown(f"#### {detail['number']} · {label('trip.type', detail['type'])}")
                    detail_grid([
                        ("Saída", fmt.datetime_br(detail["departed_at"])),
                        ("Retorno", fmt.datetime_br(detail["returned_at"])),
                        ("Km", f"{fmt.num(detail['start_km'], 1)} → {fmt.num(detail['end_km'], 1)}"),
                        ("Combustível", fmt.brl(detail["fuel_cost"])),
                        ("Outras despesas", fmt.brl(detail["other_expenses"])),
                        ("Observação", detail["notes"] or "—"),
                    ])
                    if detail["type"] == "delivery":
                        data_table(detail["sales"], {
                            "number": col_text("Pedido"), "customer": col_text("Cliente", "large"),
                            "city": col_text("Cidade"),
                            "delivery_status": col_status("Entrega", "sale.delivery_status"),
                        }, key="hist_sales", selectable=False)
                    packing_list_button(detail, "hist")
