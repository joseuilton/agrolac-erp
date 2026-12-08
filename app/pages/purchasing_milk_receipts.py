"""T20 · Recepção de leite — producers/suppliers milk with live quality preview."""

from __future__ import annotations

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import label, labeler, options
from app.services import lookup_service, milk_service
from app.ui.components import (badges, confirm_dialog, detail_grid, empty_state, kpi_row, page_header,
                               period_filter, run, safe_load, status_badge)
from app.ui.tables import col_datetime, col_money, col_qty, col_status, col_text, data_table, to_csv

CAN_EDIT = has_role("manager", "production")

page_header("Recepção de leite", "Leite de produtores e fornecedores, com análise de qualidade", "purchasing")

tab_new, tab_all = st.tabs(["Nova entrada", "Todas as entradas"])

# ======================================================================= new receipt
with tab_new:
    left, right = st.columns([1.15, 1], gap="large")

    with left:
        if not CAN_EDIT:
            st.info("Seu perfil pode apenas consultar as entradas de leite.")
        else:
            v = st.session_state.get("milk_form_version", 0)
            with st.container(border=True):
                st.markdown("**Nova entrada**")
                source = st.segmented_control("Origem", ["producer", "supplier"],
                                              format_func=labeler("milk_receipt.source"),
                                              default="producer", required=True, key=f"mr_source_{v}") or "producer"
                stype = "milk_producer" if source == "producer" else "milk_supplier"
                suppliers = safe_load(lookup_service.suppliers, (stype,), default=[])
                sup_map = {s["id"]: s for s in suppliers}
                routes = {r["id"]: r["name"] for r in safe_load(lookup_service.routes, "collection", default=[])}
                supplier_id = st.selectbox(
                    "Produtor *" if source == "producer" else "Fornecedor *",
                    list(sup_map), index=None, placeholder="Escolha…",
                    format_func=lambda i: f"{sup_map[i]['name']} · {sup_map[i]['city']}", key=f"mr_sup_{v}")
                if supplier_id and source == "producer":
                    s = sup_map[supplier_id]
                    st.caption(f"Preço base {fmt.brl(s['base_price_per_liter'])}/L · "
                               f"{routes.get(s['route_id'], 'sem linha de coleta')} · pago no fechamento")

                trips = safe_load(milk_service.open_collection_trips, default=[])
                trip_map = {t["id"]: t for t in trips}
                trip_id = None
                if trips:
                    trip_id = st.selectbox("Viagem de coleta", [None] + list(trip_map),
                                           format_func=lambda i: "— sem viagem (entrega na plataforma) —" if i is None
                                           else trip_map[i]["name"], key=f"mr_trip_{v}")

                a, b = st.columns(2)
                liters = a.number_input("Litros *", min_value=0.0, step=10.0, value=None, format="%.1f",
                                        key=f"mr_liters_{v}")
                default_shift = "morning" if fmt.now().hour < 12 else "afternoon"
                shift = b.segmented_control("Turno", options("shift"), format_func=labeler("shift"),
                                            default=default_shift, key=f"mr_shift_{v}")

                st.markdown("**Análise**")
                limits = safe_load(milk_service.current_quality_limits, default=None)
                a, b, c = st.columns(3)
                temperature = a.number_input("Temperatura °C", value=None, step=0.5, format="%.1f",
                                             key=f"mr_temp_{v}",
                                             help=f"Máximo aceito: {fmt.num(limits['temperature_max'], 0)} °C"
                                             if limits else None)
                acidity = b.number_input("Acidez °D", value=None, step=0.5, format="%.1f", key=f"mr_acid_{v}",
                                         help=f"Faixa aceita: {fmt.num(limits['acidity_min'], 0)}–"
                                              f"{fmt.num(limits['acidity_max'], 0)} °Dornic" if limits else None)
                fat = c.number_input("Gordura %", value=None, step=0.1, format="%.2f", key=f"mr_fat_{v}")
                antibiotic = st.radio("Antibiótico *", options("milk_receipt.antibiotic_test"),
                                      format_func=labeler("milk_receipt.antibiotic_test"), horizontal=True,
                                      index=0, key=f"mr_antib_{v}")

                price = None
                invoice = None
                if source == "supplier":
                    a, b = st.columns(2)
                    price = a.number_input("Preço por litro (R$) *", min_value=0.0, step=0.05, value=None,
                                           format="%.4f", key=f"mr_price_{v}")
                    invoice = b.text_input("Nº da nota", key=f"mr_inv_{v}")

                # live preview (same rule as the service: RN06/RN07)
                if limits:
                    q = milk_service.classify_quality(antibiotic, acidity, temperature, limits)
                    unit_price = (sup_map[supplier_id]["base_price_per_liter"]
                                  if supplier_id and source == "producer" else price)
                    with st.container(border=True):
                        if q.status == "approved":
                            value = fmt.brl((liters or 0) * float(unit_price or 0))
                            st.success(f"**APROVADO** · {fmt.qty(liters or 0, 'L')} × {fmt.brl(unit_price or 0)}"
                                       f" = {value}" + (" (pago no fechamento)" if source == "producer" else ""))
                        else:
                            st.error("**REPROVADO** · " + "; ".join(q.reasons) +
                                     ". O leite não entra no estoque e não será pago.")
                        for w in q.warnings:
                            st.caption(f"⚠ {w}")

                def _after_save(result) -> str:
                    st.session_state["milk_form_version"] = v + 1
                    if result["status"] == "rejected":
                        return f"Entrada registrada como REPROVADA: {result['rejection_reason']}."
                    return f"Entrada aprovada · {fmt.brl(result['total_amount'])}."

                if st.button("Registrar entrada", type="primary", icon=":material/local_drink:", width="stretch",
                             disabled=not supplier_id or not liters):
                    run(milk_service.register_receipt, {
                        "source": source, "supplier_id": supplier_id, "shift": shift, "liters": liters,
                        "temperature_c": temperature, "acidity_dornic": acidity, "fat_pct": fat,
                        "antibiotic_test": antibiotic, "price_per_liter": price, "invoice_number": invoice,
                        "trip_id": trip_id,
                    }, success=_after_save)

    with right:
        today = fmt.today()
        data = safe_load(milk_service.list_receipts, today, today, default=None)
        st.markdown("**Hoje**")
        if data:
            st.caption(f"{fmt.qty(data['approved_liters'] + data['rejected_liters'], 'L')} recebidos · "
                       f"{fmt.qty(data['rejected_liters'], 'L')} reprovados · "
                       f"{fmt.qty(data['own_liters'], 'L')} do rebanho próprio")
            rows = [r for r in data["rows"] if r["status"] != "canceled"]
            if not rows:
                empty_state("Nenhuma entrada de leite hoje.", "local_drink")
            for r in rows[:15]:
                with st.container(border=True):
                    top, right_col = st.columns([3, 1.2])
                    top.markdown(f"**{fmt.datetime_br(r['received_at'])[-5:]} · {r['supplier_name']}**")
                    right_col.markdown(status_badge("milk_receipt.status", r["status"]), unsafe_allow_html=True)
                    st.caption(f"{fmt.qty(r['liters'], 'L')} · {label('milk_receipt.source', r['source'])}"
                               + (f" · {r['rejection_reason']}" if r["rejection_reason"] else ""))

# ======================================================================= all receipts
with tab_all:
    f1, f2, f3, f4 = st.columns([2, 1.3, 1.3, 2])
    with f1:
        start, end = period_filter("mr_period", default_days=15)
    source_f = f2.selectbox("Origem", [None] + options("milk_receipt.source"),
                            format_func=lambda x: "Todas" if x is None else label("milk_receipt.source", x))
    status_f = f3.selectbox("Situação", [None] + options("milk_receipt.status"),
                            format_func=lambda x: "Todas" if x is None else label("milk_receipt.status", x))
    sups = safe_load(lookup_service.suppliers, ("milk_producer", "milk_supplier"), default=[])
    sup_names = {s["id"]: s["name"] for s in sups}
    supplier_f = f4.selectbox("Produtor/Fornecedor", [None] + list(sup_names),
                              format_func=lambda x: "Todos" if x is None else sup_names[x])

    data = safe_load(milk_service.list_receipts, start, end, source_f, supplier_f, status_f, default=None)
    if not data or not data["rows"]:
        empty_state("Nenhuma entrada de leite no período.", "local_drink")
        st.stop()

    kpi_row([
        {"label": "Litros aprovados", "value": fmt.qty(data["approved_liters"], "L")},
        {"label": "Litros reprovados", "value": fmt.qty(data["rejected_liters"], "L"),
         "foot": f"{fmt.pct(data['rejected_pct'])} do recebido",
         "tone": "danger" if data["rejected_pct"] > 3 else None},
        {"label": "Do rebanho próprio", "value": fmt.qty(data["own_liters"], "L")},
        {"label": "Valor do leite", "value": fmt.brl(data["amount"])},
    ])
    st.write("")
    columns = {
        "received_at": col_datetime("Recebido em"),
        "supplier_name": col_text("Produtor/Fornecedor", "large"),
        "source": col_status("Origem", "milk_receipt.source"),
        "liters": col_qty("Litros", unit_field=None, unit="L"),
        "acidity_dornic": col_text("Acidez °D"),
        "fat_pct": col_text("Gordura %"),
        "status": col_status("Situação", "milk_receipt.status"),
        "total_amount": col_money("Valor"),
    }
    selected = data_table(data["rows"], columns, key="milk_receipts_table")
    st.download_button("Exportar CSV", to_csv(data["rows"], columns), "entradas_leite.csv", "text/csv",
                       icon=":material/download:")

    if selected:
        with st.container(border=True):
            st.markdown(f"#### Entrada #{selected['id']} · {selected['supplier_name']}")
            badges(status_badge("milk_receipt.source", selected["source"]),
                   status_badge("milk_receipt.status", selected["status"]))
            detail_grid([
                ("Recebido em", fmt.datetime_br(selected["received_at"])),
                ("Turno", label("shift", selected["shift"]) if selected["shift"] else "—"),
                ("Litros", fmt.qty(selected["liters"], "L")),
                ("Temperatura", f"{fmt.num(selected['temperature_c'], 1)} °C" if selected["temperature_c"] is not None else "—"),
                ("Acidez", f"{fmt.num(selected['acidity_dornic'], 1)} °D" if selected["acidity_dornic"] is not None else "—"),
                ("Gordura", fmt.pct(selected["fat_pct"], 2) if selected["fat_pct"] is not None else "—"),
                ("Antibiótico", label("milk_receipt.antibiotic_test", selected["antibiotic_test"])),
                ("Preço/L", fmt.brl(selected["price_per_liter"])),
                ("Valor", fmt.brl(selected["total_amount"])),
                ("Viagem", selected["trip_number"] or "—"),
                ("Nota", selected["invoice_number"] or "—"),
                ("Registrado por", selected["user_name"] or "—"),
            ], columns=4)
            if selected["rejection_reason"]:
                st.error(f"Motivo da reprovação: {selected['rejection_reason']}")
            if selected["status"] == "canceled":
                st.caption(f"Cancelada: {selected['cancel_reason']}")
            elif selected["source"] == "own":
                st.caption("Entrada do rebanho próprio: cancele pela tela de Ordenha.")
            elif selected["settlement_id"]:
                st.caption("Esta entrada já está em um fechamento de produtor.")
            elif CAN_EDIT and st.button("Cancelar entrada", icon=":material/cancel:"):
                impacts = []
                if selected["status"] == "approved":
                    impacts.append(f"retirar {fmt.qty(selected['liters'], 'L')} de leite cru do estoque")
                if selected["source"] == "supplier" and selected["status"] == "approved":
                    impacts.append(f"cancelar a conta a pagar de {fmt.brl(selected['total_amount'])}")
                confirm_dialog("Cancelar entrada de leite", impacts,
                               lambda reason: milk_service.cancel_receipt(selected["id"], reason),
                               success="Entrada de leite cancelada.", button="Cancelar entrada")
