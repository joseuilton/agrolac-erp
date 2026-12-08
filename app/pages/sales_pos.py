"""T50 · Balcão (PDV) — fast counter sales for the town's customers."""

from __future__ import annotations

from decimal import Decimal

import streamlit as st

from app.core import fmt
from app.core.labels import labeler
from app.reports.sale_receipt import sale_receipt_pdf
from app.services import lookup_service, sales_service
from app.ui.components import empty_state, page_header, run, safe_load

CART = "pos_cart"            # {product_id: quantity(float)}
LAST = "pos_last_sale"       # result of the last counter sale
METHODS = ["cash", "pix", "debit_card", "credit_card"]

st.session_state.setdefault(CART, {})


def _clear_last():
    st.session_state.pop(LAST, None)


@st.dialog("Venda concluída", on_dismiss=_clear_last)
def success_dialog(result: dict):
    st.success(f"Venda **{result['number']}** registrada · total {fmt.brl(result['total'])}")
    if result.get("change_amount"):
        st.markdown(f"### Troco: {fmt.brl(result['change_amount'])}")
    pdf = safe_load(sale_receipt_pdf, result["id"])
    if pdf:
        st.download_button("Baixar comprovante", pdf, file_name=f"{result['number']}.pdf",
                           mime="application/pdf", icon=":material/receipt:", width="stretch")
    if st.button("Nova venda", type="primary", icon=":material/add_shopping_cart:", width="stretch"):
        _clear_last()
        st.rerun()


@st.dialog("Quantidade")
def quantity_dialog(product: dict):
    unit = product["unit"]
    available = float(product["available"])
    in_cart = float(st.session_state[CART].get(product["id"], 0))
    st.markdown(f"**{product['name']}** · {fmt.brl(product['retail_price'])}/{unit}")
    st.caption(f"Disponível: {fmt.qty(available, unit)} · no carrinho: {fmt.qty(in_cart, unit)}")
    if unit == "un":
        qty = st.number_input("Quantidade (un)", min_value=1, max_value=max(int(available - in_cart), 1), value=1,
                              step=1)
    else:
        qty = st.number_input(f"Quantidade ({unit})", min_value=0.001, max_value=max(available - in_cart, 0.001),
                              value=min(1.0, max(available - in_cart, 0.001)), step=0.1, format="%.3f",
                              help="Use a balança: até 3 casas decimais.")
    st.caption(f"Subtotal: {fmt.brl(float(qty) * float(product['retail_price']))}")
    if st.button("Adicionar ao carrinho", type="primary", width="stretch",
                 disabled=in_cart + float(qty) > available + 1e-9):
        st.session_state[CART][product["id"]] = round(in_cart + float(qty), 3)
        st.rerun()


page_header("Balcão (PDV)", "Venda rápida para o pessoal da cidade", "sales")

if LAST in st.session_state:
    success_dialog(st.session_state[LAST])

catalog = safe_load(sales_service.catalog, default=[])
by_id = {p["id"]: p for p in catalog}
max_discount = float(safe_load(sales_service.discount_limit, default=Decimal("0")) or 0)

left, right = st.columns([3, 2], gap="large")

# --------------------------------------------------------------------------- product tiles
with left:
    search = st.text_input("Buscar produto", placeholder="Nome ou código", label_visibility="collapsed",
                           key="pos_search")
    items = [p for p in catalog if not search or search.lower() in p["name"].lower()
             or search.lower() in p["code"].lower()]
    if not items:
        empty_state("Nenhum produto acabado encontrado.", "inventory_2")
    cols = st.columns(3)
    for i, p in enumerate(items):
        with cols[i % 3]:
            with st.container(border=True):
                has_stock = p["available"] > 0
                st.markdown(
                    f"<div class='al-tile-name'>{p['name']}</div>"
                    f"<div class='al-tile-price'>{fmt.brl(p['retail_price'])}"
                    f"<span class='al-muted'>/{p['unit']}</span></div>"
                    f"<div class='al-tile-stock'>{fmt.qty(p['available'], p['unit'])} disp."
                    f"{(' · vence ' + fmt.date_br(p['next_expiry'])) if p['next_expiry'] else ''}</div>",
                    unsafe_allow_html=True,
                )
                if st.button("Adicionar" if has_stock else "Sem estoque", key=f"tile_{p['id']}",
                             disabled=not has_stock, width="stretch", icon=":material/add:"):
                    quantity_dialog(p)


# --------------------------------------------------------------------------- cart
@st.fragment
def cart_panel():
    cart: dict = st.session_state[CART]
    with st.container(border=True):
        st.markdown("#### Venda atual")
        customers = safe_load(lookup_service.customers, None, True, default=[])
        customer_ids = [c["id"] for c in customers] or [1]
        names = {c["id"]: c["name"] for c in customers}
        customer_id = st.selectbox("Cliente", customer_ids, format_func=lambda i: names.get(i, "Consumidor final"),
                                   key="pos_customer")

        if not cart:
            st.caption("Carrinho vazio. Toque em um produto para adicionar.")
        subtotal = 0.0
        for pid, qty in list(cart.items()):
            p = by_id.get(pid)
            if p is None:
                cart.pop(pid)
                continue
            line = float(qty) * float(p["retail_price"])
            subtotal += line
            a, b, c = st.columns([5, 3, 1], vertical_alignment="center")
            a.markdown(f"**{p['name']}**  \n<span class='al-muted'>{fmt.qty(qty, p['unit'])} × "
                       f"{fmt.brl(p['retail_price'])}</span>", unsafe_allow_html=True)
            b.markdown(f"<div style='text-align:right;font-weight:600'>{fmt.brl(line)}</div>",
                       unsafe_allow_html=True)
            if c.button(":material/delete:", key=f"rm_{pid}", help="Remover"):
                cart.pop(pid)
                st.rerun(scope="fragment")

        st.divider()
        discount = st.number_input("Desconto (%)", min_value=0.0, max_value=max_discount, value=0.0, step=1.0,
                                   key="pos_discount", help=f"Máximo para o seu perfil: {fmt.pct(max_discount)}")
        total = round(subtotal * (1 - discount / 100), 2)
        st.markdown(f"<div style='display:flex;justify-content:space-between'><span>Subtotal</span>"
                    f"<span>{fmt.brl(subtotal)}</span></div>"
                    f"<div style='display:flex;justify-content:space-between;font-size:24px;font-weight:700'>"
                    f"<span>TOTAL</span><span>{fmt.brl(total)}</span></div>", unsafe_allow_html=True)

        method = st.segmented_control("Pagamento", METHODS, format_func=labeler("sale.payment_method"),
                                      default="cash", key="pos_method", required=True)
        received = None
        if method == "cash":
            received = st.number_input("Valor recebido (R$)", min_value=0.0, value=float(total), step=1.0,
                                       key="pos_received")
            change = received - total
            if change < 0:
                st.warning(f"Faltam {fmt.brl(-change)}.")
            else:
                st.markdown(f"**Troco: {fmt.brl(change)}**")

        can_finish = bool(cart) and method is not None and (method != "cash" or (received or 0) >= total)
        if st.button("FINALIZAR VENDA", type="primary", width="stretch", icon=":material/check_circle:",
                     disabled=not can_finish, shortcut="F2"):
            items = [{"product_id": pid, "quantity": qty, "discount_pct": 0} for pid, qty in cart.items()]

            def _done(result):
                st.session_state[LAST] = result
                st.session_state[CART] = {}
                return f"Venda {result['number']} concluída."

            run(sales_service.counter_sale, items, method, amount_received=received, customer_id=customer_id,
                discount_pct=discount, success=_done)
        if cart and st.button("Limpar carrinho", width="stretch", icon=":material/remove_shopping_cart:"):
            st.session_state[CART] = {}
            st.rerun()


with right:
    cart_panel()
