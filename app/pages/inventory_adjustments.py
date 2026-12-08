"""T42 · Ajustes e descartes (inventário, descarte e consumo do rebanho)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.core.labels import labeler, options
from app.services import lookup_service, stock_service
from app.ui.components import empty_state, page_header, run, safe_load

CAN_BIG_ADJUST = has_role("manager")
prefill = st.session_state.get("adj_prefill") or {}

page_header("Ajustes e descartes", "Inventário, descarte de perdas e consumo do rebanho", "inventory")


def product_select(key: str, categories: tuple[str, ...] | None, preselect: int | None = None) -> int | None:
    products = lookup_service.products(categories)
    names = {p["id"]: f"{p['name']} ({p['code']})" for p in products}
    ids = list(names)
    return st.selectbox("Produto *", ids, key=key, index=ids.index(preselect) if preselect in ids else None,
                        format_func=lambda i: names[i], placeholder="Escolha o produto")


def batch_select(position: dict, key: str, preselect: int | None = None) -> int | None:
    batches = position["batches"]
    if not batches:
        st.info("Este produto não tem lotes com saldo.")
        return None
    names = {b["batch_id"]: f"{b['code']} · saldo {fmt.qty(b['balance'], b['unit'])} · validade "
                            f"{fmt.date_br(b['expires_on'])}" + (" (vencido)" if b["days_left"] < 0 else "")
             for b in batches}
    ids = list(names)
    return st.selectbox("Lote *", ids, key=key, index=ids.index(preselect) if preselect in ids else 0,
                        format_func=lambda i: names[i])


tab_names = ["Inventário", "Descarte", "Consumo do rebanho"]
if prefill.get("tab") == "discard":
    st.info("Descarte pré-preenchido a partir do lote selecionado. Confira e confirme na aba **Descarte**.")
tab_inv, tab_discard, tab_herd = st.tabs(tab_names)

# ----------------------------------------------------------------- inventory count
with tab_inv:
    st.caption("Informe a quantidade contada fisicamente. O sistema calcula a diferença e registra o ajuste. "
               "Ajustes acima de 10% do saldo exigem Gerente ou Administrador.")
    product_id = product_select("inv_product", None)
    if product_id:
        pos = safe_load(stock_service.product_position, product_id)
        if pos:
            unit = pos["unit"]
            batch_id = None
            system_qty = pos["balance"]
            if pos["tracks_batch"]:
                batch_id = batch_select(pos, "inv_batch")
                system_qty = next((b["balance"] for b in pos["batches"] if b["batch_id"] == batch_id), None)
        if pos and system_qty is not None:
            c1, c2, c3 = st.columns(3)
            c1.metric("Saldo no sistema", fmt.qty(system_qty, unit))
            counted = c2.number_input(f"Quantidade contada ({unit}) *", min_value=0.0, value=float(system_qty),
                                      step=1.0 if unit == "un" else 0.5, key="inv_counted")
            diff = counted - float(system_qty)
            pct = abs(diff) / float(system_qty) * 100 if system_qty else (100 if diff else 0)
            c3.metric("Diferença", ("+" if diff > 0 else "") + fmt.qty(diff, unit),
                      delta=f"{fmt.num(pct, 1)}%" if diff else None, delta_color="off")
            if pct > 10 and not CAN_BIG_ADJUST:
                st.warning("Diferença acima de 10%: peça a um gerente para registrar este ajuste.")
            reason = st.text_input("Motivo *", key="inv_reason", placeholder="Ex.: contagem mensal da câmara fria")
            if st.button("Registrar ajuste", type="primary", key="inv_go",
                         disabled=diff == 0 or not reason.strip() or (pct > 10 and not CAN_BIG_ADJUST)):
                run(stock_service.adjust, product_id, batch_id, counted, reason.strip(),
                    success=lambda r: f"Ajuste registrado: {('+' if r['difference'] > 0 else '')}"
                                      f"{fmt.qty(r['difference'], r['unit'])}.")

# ----------------------------------------------------------------- discard
with tab_discard:
    st.caption("Registre perdas: lotes vencidos, avarias, problemas de qualidade ou leite cru impróprio.")
    product_id = product_select("disc_product", None, prefill.get("product_id"))
    if product_id:
        pos = safe_load(stock_service.product_position, product_id)
        if pos:
            unit = pos["unit"]
            batch_id = None
            available = pos["balance"]
            if pos["tracks_batch"]:
                batch_id = batch_select(pos, "disc_batch", prefill.get("batch_id"))
                if batch_id is not None:
                    available = next(b["balance"] for b in pos["batches"] if b["batch_id"] == batch_id)
                else:
                    available = 0
            if available > 0:
                c1, c2 = st.columns(2)
                qty = c1.number_input(f"Quantidade ({unit}) *", min_value=0.0, max_value=float(available),
                                      value=float(available) if pos["tracks_batch"] else 0.0,
                                      step=1.0 if unit == "un" else 0.5, key="disc_qty",
                                      help=f"Disponível: {fmt.qty(available, unit)}")
                reasons = options("discard.reason")
                reason_code = c2.selectbox("Motivo *", reasons, format_func=labeler("discard.reason"),
                                           index=reasons.index(prefill.get("reason", "expired"))
                                           if prefill.get("reason") in reasons else 0, key="disc_reason")
                notes = st.text_input("Observação", key="disc_notes")
                if st.button("Registrar descarte", type="primary", key="disc_go", disabled=qty <= 0):
                    st.session_state.pop("adj_prefill", None)
                    run(stock_service.discard, product_id, batch_id, qty, reason_code, notes or None,
                        success=f"Descarte de {fmt.qty(qty, unit)} registrado.")
            elif not pos["tracks_batch"]:
                st.info("Sem saldo para descartar.")

    st.divider()
    st.markdown("##### Descartar todos os lotes vencidos")
    alerts = safe_load(stock_service.alerts, default=None)
    expired = alerts["expired"] if alerts else []
    if not expired:
        empty_state("Nenhum lote vencido com saldo. 👏", "verified")
    else:
        df = pd.DataFrame([{
            "Descartar": True,
            "Lote": b["code"],
            "Produto": b["product"],
            "Validade": fmt.date_br(b["expires_on"]),
            "Saldo": fmt.qty(b["balance"], b["unit"]),
            "Valor": fmt.brl(b["balance"] * b["unit_cost"]),
        } for b in expired])
        edited = st.data_editor(df, hide_index=True, width="stretch", key="expired_editor",
                                disabled=["Lote", "Produto", "Validade", "Saldo", "Valor"],
                                column_config={"Descartar": st.column_config.CheckboxColumn("Descartar")})
        chosen = [b["batch_id"] for b, keep in zip(expired, edited["Descartar"].tolist()) if keep]
        total = sum(b["balance"] * b["unit_cost"] for b, keep in zip(expired, edited["Descartar"].tolist()) if keep)
        st.caption(f"{len(chosen)} lote(s) selecionado(s) · perda de {fmt.brl(total)}")
        if st.button("Descartar lotes selecionados", type="primary", disabled=not chosen, key="disc_all"):
            run(stock_service.discard_expired, chosen, "Descarte em lote de vencidos",
                success=lambda n: f"{n} lote(s) vencido(s) descartado(s).")

# ----------------------------------------------------------------- herd consumption
with tab_herd:
    st.caption("Ração, sal mineral e medicamentos usados no rebanho. Esse custo entra no custo real do "
               "litro de leite próprio.")
    product_id = product_select("herd_product", ("herd_input",))
    if product_id:
        pos = safe_load(stock_service.product_position, product_id)
        if pos:
            unit = pos["unit"]
            c1, c2, c3 = st.columns(3)
            c1.metric("Saldo", fmt.qty(pos["balance"], unit))
            qty = c2.number_input(f"Quantidade ({unit}) *", min_value=0.0, max_value=float(max(pos["balance"], 0)),
                                  step=1.0, key="herd_qty")
            use_date = c3.date_input("Data *", value=fmt.today(), max_value=fmt.today(), format="DD/MM/YYYY",
                                     key="herd_date")
            notes = st.text_input("Observação", key="herd_notes", placeholder="Ex.: trato da manhã, lote de vacas secas")
            st.caption(f"Custo estimado: {fmt.brl(qty * float(pos['average_cost']))}")
            if st.button("Registrar consumo", type="primary", key="herd_go", disabled=qty <= 0):
                run(stock_service.internal_use, product_id, qty, use_date, notes or None,
                    success=f"Consumo de {fmt.qty(qty, unit)} registrado.")
