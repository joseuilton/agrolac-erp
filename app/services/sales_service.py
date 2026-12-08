"""VEN-01..08 — sales (wholesale orders, counter/POS sales, cancellations and returns)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user, current_user_id, has_role, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import AppError, BusinessRuleError, PermissionDenied, ValidationError
from app.core.validation import validate
from app.repositories import base_repo, sales_repo, stock_repo
from app.schemas.sales import CounterSaleIn, OrderIn, ReturnIn
from app.services import finance_core, stock_core
from app.services.customer_service import WALK_IN_CUSTOMER_ID, credit_position_in

ROLES_SELL = ("manager", "sales")
ROLES_VIEW = ("manager", "sales", "finance", "production")
HUNDRED = Decimal("100")
ZERO = Decimal("0")


# --------------------------------------------------------------------------- helpers
def max_discount_pct(uow: UnitOfWork | None = None) -> Decimal:
    """RN22 — discount ceiling for the current user's role."""
    user = current_user()
    if user is not None and user.role in ("admin", "manager"):
        return settings.get_decimal("sales.max_discount_manager_pct", "15", uow=uow)
    return settings.get_decimal("sales.max_discount_sales_pct", "5", uow=uow)


def _price_items(uow: UnitOfWork, items, channel: str, global_discount: Decimal = ZERO) -> tuple[list[dict], dict]:
    """Validate products, apply the channel price table and discounts (RN22)."""
    limit = max_discount_pct(uow)
    priced, gross_total, net_total = [], ZERO, ZERO
    for item in items:
        product = stock_repo.get_product(uow, item.product_id)
        if product["category"] != "finished_good" or not product["active"]:
            raise ValidationError(f"{product['name']} não é um produto acabado ativo para venda.")
        price = product["wholesale_price"] if channel == "wholesale" else product["retail_price"]
        if not price:
            raise ValidationError(f"{product['name']} está sem preço de {'atacado' if channel == 'wholesale' else 'varejo'}.")
        discount = fmt.to_decimal(item.discount_pct if item.discount_pct else global_discount, 2)
        if discount > limit:
            raise BusinessRuleError(
                "RN22", f"Desconto de {fmt.pct(discount)} em {product['name']} acima do permitido para o seu "
                        f"perfil ({fmt.pct(limit)})."
            )
        quantity = fmt.quantity(item.quantity)
        if product["unit"] == "un" and quantity != quantity.to_integral_value():
            raise ValidationError(f"{product['name']} é vendido por unidade: informe uma quantidade inteira.")
        gross = fmt.money(quantity * price)
        subtotal = fmt.money(quantity * price * (HUNDRED - discount) / HUNDRED)
        gross_total += gross
        net_total += subtotal
        priced.append({
            "product_id": product["id"], "product": product["name"], "unit": product["unit"],
            "quantity": quantity, "unit_price": fmt.to_decimal(price, 4), "discount_pct": discount,
            "subtotal": subtotal,
        })
    totals = {"subtotal": gross_total, "discount_amount": gross_total - net_total, "total": net_total}
    return priced, totals


def _insert_items(uow: UnitOfWork, sale_id: int, priced: list[dict]) -> list[int]:
    ids = []
    for p in priced:
        ids.append(uow.insert("sale_item", {
            "sale_id": sale_id, "product_id": p["product_id"], "quantity": p["quantity"],
            "unit_price": p["unit_price"], "discount_pct": p["discount_pct"], "subtotal": p["subtotal"],
        }))
    return ids


def _availability_warnings(uow: UnitOfWork, priced: list[dict]) -> list[str]:
    warnings = []
    for p in priced:
        available = stock_core.sellable_balance(uow, p["product_id"])
        if available < p["quantity"]:
            warnings.append(f"Estoque disponível de {p['product']}: {fmt.qty(available, p['unit'])} "
                            f"(pedido: {fmt.qty(p['quantity'], p['unit'])}).")
    return warnings


def _credit_check(uow: UnitOfWork, customer_id: int, total: Decimal, raise_error: bool) -> list[str]:
    """RN23/RN24. Returns warnings, or raises when ``raise_error``."""
    pos = credit_position_in(uow, customer_id)
    problems = []
    if pos["blocked_for_installments"]:
        problems.append(("RN24",
                         f"{pos['name']} tem {fmt.brl(pos['overdue_amount'])} vencidos há "
                         f"{pos['max_days_overdue']} dias (tolerância {pos['tolerance_days']} dias). "
                         "Venda a prazo bloqueada; à vista continua liberada."))
    if pos["available"] < total:
        problems.append(("RN23",
                         f"Crédito insuficiente: limite {fmt.brl(pos['credit_limit'])}, em aberto "
                         f"{fmt.brl(pos['open_amount'])}, disponível {fmt.brl(pos['available'])}, "
                         f"venda de {fmt.brl(total)}. Fature à vista ou registre um recebimento."))
    if problems and raise_error:
        rule, message = problems[0]
        raise BusinessRuleError(rule, message)
    return [m for _, m in problems]


def _deduct_stock(uow: UnitOfWork, sale_id: int) -> tuple[Decimal, list[dict]]:
    """FEFO allocation for every item of the sale (RN21). Returns total cost and allocations."""
    stock_core.refresh_expired(uow)
    items = sorted(sales_repo.sale_items(uow, sale_id), key=lambda i: i["product_id"])
    total_cost, used = ZERO, []
    for item in items:
        allocations = stock_core.allocate_fefo(uow, item["product_id"], item["quantity"])
        item_cost = ZERO
        for alloc in allocations:
            stock_core.add_movement(
                uow, product_id=item["product_id"], type="sale", quantity=-alloc.quantity,
                unit_cost=alloc.unit_cost, batch_id=alloc.batch_id, sale_item_id=item["id"],
            )
            item_cost += alloc.quantity * fmt.to_decimal(alloc.unit_cost)
            used.append({"product": item["product"], "batch": alloc.batch_code, "quantity": alloc.quantity,
                         "unit": item["unit"], "expires_on": alloc.expires_on})
        unit_cost = fmt.to_decimal(item_cost / item["quantity"], 4)
        uow.execute("update sale_item set unit_cost = :c where id = :id", c=unit_cost, id=item["id"])
        total_cost += item_cost
    return fmt.money(total_cost), used


def _create_receivables(uow: UnitOfWork, sale: dict, account_id: int | None) -> int | None:
    """RN26: every invoiced sale generates receivables; cash sales are settled at once."""
    total = fmt.money(sale["total"])
    if total <= 0:
        return None
    today = fmt.today()
    if sale["payment_terms"] == "installments":
        parts = finance_core.split_installments(total, sale["installments"])
        first_due = today + timedelta(days=sale["term_days"] or 0)
        dates = finance_core.installment_dates(first_due, len(parts), 30)
        for i, (amount, due) in enumerate(zip(parts, dates), start=1):
            finance_core.create_receivable(
                uow, description=f"Venda {sale['number']} ({i}/{len(parts)})", customer_id=sale["customer_id"],
                amount=amount, due_date=due, source="sale", category_code="SALES", sale_id=sale["id"],
                installment=i, total_installments=len(parts),
            )
        return None
    account_id = account_id or finance_core.default_account_for(uow, sale["payment_method"])
    receivable_id = finance_core.create_receivable(
        uow, description=f"Venda {sale['number']}", customer_id=sale["customer_id"], amount=total,
        due_date=today, source="sale", category_code="SALES", sale_id=sale["id"],
    )
    finance_core.settle_receivable(uow, receivable_id, today, account_id)
    return account_id


# --------------------------------------------------------------------------- VEN-01
@require_role(*ROLES_VIEW)
def availability(product_id: int, channel: str = "wholesale") -> dict:
    with read() as uow:
        product = stock_repo.get_product(uow, product_id)
        batches = stock_repo.sellable_batches(uow, product_id, fmt.today())
        return {
            "product_id": product_id,
            "product": product["name"],
            "unit": product["unit"],
            "available": sum((b["balance"] for b in batches), ZERO),
            "next_expiry": batches[0]["expires_on"] if batches else None,
            "price": product["wholesale_price"] if channel == "wholesale" else product["retail_price"],
        }


@require_role(*ROLES_VIEW)
def catalog() -> list[dict]:
    """Finished goods with prices, sellable balance and next expiry (POS tiles, order editor)."""
    with read() as uow:
        return sales_repo.pos_catalog(uow, fmt.today())


@require_role(*ROLES_SELL)
def discount_limit() -> Decimal:
    return max_discount_pct()


# --------------------------------------------------------------------------- VEN-02/03
def _order_values(uow: UnitOfWork, dto: OrderIn) -> tuple[dict, list[dict], list[str]]:
    customer = base_repo.get(uow, "customer", dto.customer_id)
    if not customer["active"]:
        raise BusinessRuleError("RN04", "Cliente inativo não pode receber pedidos.")
    if customer["type"] != "wholesale" or customer["id"] == WALK_IN_CUSTOMER_ID:
        raise ValidationError("Pedidos de atacado são apenas para clientes do tipo Atacado.")
    priced, totals = _price_items(uow, dto.items, "wholesale")
    if dto.payment_terms == "cash":
        installments, term_days = 1, 0
    else:
        installments = dto.installments
        term_days = dto.term_days if dto.term_days is not None else customer["payment_term_days"]
    warnings = _availability_warnings(uow, priced)
    if dto.payment_terms == "installments":
        warnings += _credit_check(uow, customer["id"], totals["total"], raise_error=False)
    header = {
        "customer_id": customer["id"], "payment_terms": dto.payment_terms, "payment_method": dto.payment_method,
        "installments": installments, "term_days": term_days, "notes": dto.notes, **totals,
    }
    return header, priced, warnings


@require_role(*ROLES_SELL)
def create_order(customer_id: int, items: list[dict], payment_terms: str, payment_method: str,
                 installments: int = 1, term_days: int | None = None, notes: str | None = None,
                 invoice_now: bool = False) -> dict:
    """VEN-02. Registers a wholesale order (no stock/financial effect).

    With ``invoice_now`` the order is invoiced right after in a separate transaction; if the
    invoice fails the order stays saved and the reason is returned in ``warnings``.
    """
    dto = validate(OrderIn, dict(customer_id=customer_id, items=items, payment_terms=payment_terms,
                                 payment_method=payment_method, installments=installments,
                                 term_days=term_days, notes=notes))
    with UnitOfWork() as uow:
        header, priced, warnings = _order_values(uow, dto)
        number = uow.next_number("PV")
        sale_id = uow.insert("sale", {
            **header, "number": number, "channel": "wholesale", "status": "order",
            "delivery_status": "pending", "ordered_at": fmt.now(), "created_at": fmt.now(),
            "created_by": current_user_id(),
        })
        _insert_items(uow, sale_id, priced)
        audit.log(uow, "create", "sale", sale_id, {"number": number, "total": header["total"]})
    result = {"id": sale_id, "number": number, "total": header["total"], "warnings": warnings, "invoiced": False}
    if invoice_now:
        try:
            invoice(sale_id)
            result["invoiced"] = True
            result["warnings"] = []
        except AppError as exc:
            result["warnings"] = [f"Pedido salvo, mas não faturado: {exc.message}"]
    return result


@require_role(*ROLES_SELL)
def update_order(sale_id: int, customer_id: int, items: list[dict], payment_terms: str, payment_method: str,
                 installments: int = 1, term_days: int | None = None, notes: str | None = None) -> dict:
    """VEN-03. Only while status = order."""
    dto = validate(OrderIn, dict(customer_id=customer_id, items=items, payment_terms=payment_terms,
                                 payment_method=payment_method, installments=installments,
                                 term_days=term_days, notes=notes))
    with UnitOfWork() as uow:
        sale = sales_repo.lock_sale(uow, sale_id)
        if sale["status"] != "order":
            raise BusinessRuleError("RN03", "Só é possível editar pedidos com status Pedido.")
        header, priced, warnings = _order_values(uow, dto)
        sales_repo.delete_items(uow, sale_id)
        _insert_items(uow, sale_id, priced)
        uow.update("sale", sale_id, header)
        audit.log(uow, "update", "sale", sale_id, {"total": header["total"], "items": len(priced)})
    return {"id": sale_id, "number": sale["number"], "warnings": warnings}


# --------------------------------------------------------------------------- VEN-04
@require_role(*ROLES_SELL)
def invoice(sale_id: int, financial_account_id: int | None = None) -> dict:
    """VEN-04. Credit check, FEFO stock deduction and receivables in one transaction."""
    with UnitOfWork() as uow:
        sale = sales_repo.lock_sale(uow, sale_id)
        if sale["status"] != "order":
            raise BusinessRuleError("RN03", "Só é possível faturar pedidos com status Pedido.")
        if sale["payment_terms"] == "installments":
            uow.one("select id from customer where id = :id for update", id=sale["customer_id"])
            _credit_check(uow, sale["customer_id"], fmt.money(sale["total"]), raise_error=True)
        total_cost, used = _deduct_stock(uow, sale_id)
        account_id = _create_receivables(uow, sale, financial_account_id)
        uow.update("sale", sale_id, {
            "status": "invoiced", "invoiced_at": fmt.now(), "total_cost": total_cost,
            "financial_account_id": account_id, "delivery_status": "pending",
        })
        audit.log(uow, "invoice", "sale", sale_id, {"number": sale["number"], "total": sale["total"],
                                                    "cost": total_cost})
    return {"id": sale_id, "number": sale["number"], "batches": used}


# --------------------------------------------------------------------------- VEN-05
@require_role(*ROLES_SELL)
def counter_sale(items: list[dict], payment_method: str, amount_received=None, customer_id: int | None = None,
                 financial_account_id: int | None = None, discount_pct=0) -> dict:
    """VEN-05. Create and invoice a counter (POS) sale in a single call."""
    dto = validate(CounterSaleIn, dict(items=items, payment_method=payment_method, amount_received=amount_received,
                                       customer_id=customer_id, financial_account_id=financial_account_id,
                                       discount_pct=discount_pct))
    with UnitOfWork() as uow:
        customer_id = dto.customer_id or WALK_IN_CUSTOMER_ID
        customer = base_repo.get(uow, "customer", customer_id)
        if not customer["active"]:
            raise BusinessRuleError("RN04", "Cliente inativo.")
        priced, totals = _price_items(uow, dto.items, "counter", fmt.to_decimal(dto.discount_pct, 2))
        received, change = None, None
        if dto.payment_method == "cash":
            if dto.amount_received is None:
                raise ValidationError("Informe o valor recebido em dinheiro.")
            received = fmt.money(dto.amount_received)
            if received < totals["total"]:
                raise BusinessRuleError("RN25", f"Valor recebido ({fmt.brl(received)}) menor que o total "
                                                f"({fmt.brl(totals['total'])}).")
            change = received - totals["total"]
        number = uow.next_number("BL")
        now = fmt.now()
        sale_id = uow.insert("sale", {
            "number": number, "channel": "counter", "customer_id": customer_id, "ordered_at": now,
            "status": "order", "delivery_status": "not_applicable", "payment_terms": "cash",
            "payment_method": dto.payment_method, "installments": 1, "term_days": 0,
            "amount_received": received, "change_amount": change, "created_at": now,
            "created_by": current_user_id(), **totals,
        })
        _insert_items(uow, sale_id, priced)
        total_cost, used = _deduct_stock(uow, sale_id)
        sale = {**totals, "id": sale_id, "number": number, "customer_id": customer_id, "payment_terms": "cash",
                "payment_method": dto.payment_method, "installments": 1, "term_days": 0}
        account_id = _create_receivables(uow, sale, dto.financial_account_id)
        uow.update("sale", sale_id, {"status": "invoiced", "invoiced_at": now, "total_cost": total_cost,
                                     "financial_account_id": account_id})
        audit.log(uow, "create", "sale", sale_id, {"number": number, "channel": "counter", "total": totals["total"]})
    return {"id": sale_id, "number": number, "total": totals["total"], "change_amount": change, "batches": used}


# --------------------------------------------------------------------------- VEN-06
@require_role(*ROLES_SELL)
def cancel(sale_id: int, reason: str) -> None:
    """VEN-06 / RN27."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Informe o motivo do cancelamento.")
    with UnitOfWork() as uow:
        sale = sales_repo.lock_sale(uow, sale_id)
        if sale["status"] == "canceled":
            raise BusinessRuleError("RN03", "Esta venda já está cancelada.")
        if sale["status"] == "invoiced":
            if sale["delivery_status"] in ("in_transit", "delivered", "returned"):
                raise BusinessRuleError("RN27", "Venda em rota ou entregue não pode ser cancelada: registre uma devolução.")
            if sales_repo.returns_of_sale(uow, sale_id):
                raise BusinessRuleError("RN27", "Venda com devolução registrada não pode ser cancelada.")
            titles = sales_repo.receivables(uow, sale_id, fmt.today())
            received = [t for t in titles if t["status"] == "received"]
            if sale["payment_terms"] == "installments" and received:
                raise BusinessRuleError("RN27", "Há parcela recebida. Estorne o recebimento no Financeiro antes de cancelar.")
            if received and not has_role("manager"):
                raise PermissionDenied("Cancelar venda à vista (com estorno do caixa) é permitido só a Gerente/Admin.")
            for title in titles:
                if title["status"] == "received":
                    finance_core.reverse_settlement(uow, "receivable", title["id"], f"Cancelamento {sale['number']}")
                if title["status"] != "canceled":
                    finance_core.cancel_title(uow, "receivable", title["id"], reason)
            for item in sales_repo.sale_items(uow, sale_id):
                stock_core.reverse_origin(uow, "sale_item_id", item["id"], f"Cancelamento {sale['number']}: {reason}")
        uow.update("sale", sale_id, {
            "status": "canceled", "canceled_at": fmt.now(), "canceled_by": current_user_id(),
            "cancel_reason": reason, "trip_id": None,
            "delivery_status": "not_applicable" if sale["channel"] == "counter" else sale["delivery_status"],
        })
        audit.log(uow, "cancel", "sale", sale_id, {"number": sale["number"], "reason": reason})


# --------------------------------------------------------------------------- VEN-07
def _returnable(uow: UnitOfWork, sale_id: int) -> list[dict]:
    items = {i["id"]: i for i in sales_repo.sale_items(uow, sale_id)}
    returned = sales_repo.returned_quantities(uow, sale_id)
    rows = []
    for b in sales_repo.sold_batches(uow, sale_id):
        item = items[b["sale_item_id"]]
        already = returned.get((b["sale_item_id"], b["batch_id"]), ZERO)
        rows.append({
            "sale_item_id": b["sale_item_id"], "batch_id": b["batch_id"], "batch_code": b["batch_code"],
            "expires_on": b["expires_on"], "product": item["product"], "unit": item["unit"],
            "unit_price": item["unit_price"], "discount_pct": item["discount_pct"],
            "unit_cost": b["unit_cost"], "sold": b["quantity"], "returned": already,
            "available": b["quantity"] - already,
        })
    return rows


@require_role(*ROLES_VIEW)
def returnable_items(sale_id: int) -> list[dict]:
    with read() as uow:
        return _returnable(uow, sale_id)


def return_destination(reason: str, expires_on: date) -> str:
    """RN28 — restock only when the batch is within shelf life and not damaged/expired."""
    if reason in ("damaged", "expired") or expires_on < fmt.today():
        return "discard"
    return "restock"


@require_role(*ROLES_SELL)
def register_return(sale_id: int, items: list[dict], reason: str, refund_method: str,
                    financial_account_id: int | None = None, notes: str | None = None) -> dict:
    """VEN-07 / RN28."""
    dto = validate(ReturnIn, dict(sale_id=sale_id, items=items, reason=reason, refund_method=refund_method,
                                  financial_account_id=financial_account_id, notes=notes))
    with UnitOfWork() as uow:
        sale = sales_repo.lock_sale(uow, dto.sale_id)
        if sale["status"] != "invoiced":
            raise BusinessRuleError("RN28", "Só é possível devolver vendas faturadas.")
        available = {(r["sale_item_id"], r["batch_id"]): r for r in _returnable(uow, dto.sale_id)}
        lines = []
        for item in dto.items:
            row = available.get((item.sale_item_id, item.batch_id))
            if row is None:
                raise ValidationError("Item/lote informado não pertence a esta venda.")
            quantity = fmt.quantity(item.quantity)
            if quantity > row["available"]:
                raise BusinessRuleError(
                    "RN28", f"{row['product']} (lote {row['batch_code']}): quantidade a devolver "
                            f"{fmt.qty(quantity, row['unit'])} maior que a disponível {fmt.qty(row['available'], row['unit'])}."
                )
            row["available"] -= quantity  # same item/batch may appear in more than one line
            amount = fmt.money(quantity * row["unit_price"] * (HUNDRED - row["discount_pct"]) / HUNDRED)
            lines.append((row, quantity, amount, return_destination(dto.reason, row["expires_on"])))
        total = sum((l[2] for l in lines), ZERO)

        number = uow.next_number("DV")
        now = fmt.now()
        return_id = uow.insert("sale_return", {
            "number": number, "sale_id": dto.sale_id, "returned_at": now, "reason": dto.reason,
            "refund_method": dto.refund_method, "financial_account_id": None, "total_amount": total,
            "notes": dto.notes, "created_at": now, "created_by": current_user_id(),
        })
        for row, quantity, amount, destination in lines:
            item_id = uow.insert("sale_return_item", {
                "sale_return_id": return_id, "sale_item_id": row["sale_item_id"], "batch_id": row["batch_id"],
                "quantity": quantity, "amount": amount, "destination": destination,
            })
            product_id = uow.scalar("select product_id from sale_item where id = :id", id=row["sale_item_id"])
            stock_core.add_movement(uow, product_id=product_id, type="sale_return", quantity=quantity,
                                    unit_cost=row["unit_cost"], batch_id=row["batch_id"],
                                    sale_return_item_id=item_id, reason=f"Devolução {number}")
            if destination == "discard":
                stock_core.add_movement(uow, product_id=product_id, type="discard", quantity=-quantity,
                                        unit_cost=row["unit_cost"], batch_id=row["batch_id"],
                                        sale_return_item_id=item_id,
                                        reason=f"Devolução {number} descartada ({dto.reason})")

        # Financial treatment
        account_id = None
        if total > 0 and dto.refund_method == "deduction":
            remaining = total
            for title in sales_repo.open_receivables_for_deduction(uow, dto.sale_id):
                if remaining <= 0:
                    break
                open_amount = title["amount"] - title["deducted_amount"]
                take = min(open_amount, remaining)
                deducted = title["deducted_amount"] + take
                values = {"deducted_amount": deducted}
                if deducted >= title["amount"]:
                    values.update({"status": "received", "received_on": fmt.today(), "amount_received": ZERO})
                uow.update("account_receivable", title["id"], values)
                remaining -= take
            if remaining > 0:
                raise BusinessRuleError(
                    "RN28", f"Os títulos em aberto da venda não cobrem o abatimento ({fmt.brl(remaining)} restante). "
                            "Use o reembolso."
                )
        elif total > 0:
            account_id = dto.financial_account_id or sale["financial_account_id"] or \
                finance_core.default_account_for(uow, sale["payment_method"])
            finance_core.post_entry(
                uow, account_id=account_id, type="outflow", amount=total, source="refund",
                description=f"Reembolso da devolução {number} (venda {sale['number']})",
                category_id_=finance_core.category_id(uow, "SALES_RETURNS"), sale_return_id=return_id,
            )
            uow.update("sale_return", return_id, {"financial_account_id": account_id})

        sold, returned = sales_repo.returned_vs_sold(uow, dto.sale_id)
        if sale["channel"] == "wholesale" and returned >= sold:
            uow.update("sale", dto.sale_id, {"delivery_status": "returned"})
        audit.log(uow, "create", "sale_return", return_id,
                  {"number": number, "sale": sale["number"], "total": total, "reason": dto.reason})
    return {"id": return_id, "number": number, "total": total,
            "destinations": [{"product": l[0]["product"], "batch": l[0]["batch_code"], "destination": l[3]}
                             for l in lines]}


# --------------------------------------------------------------------------- VEN-08
@require_role(*ROLES_VIEW)
def list_sales(start: date | None = None, end: date | None = None, channel: str | None = None,
               status: str | None = None, delivery_status: str | None = None, customer_id: int | None = None,
               search: str | None = None) -> list[dict]:
    with read() as uow:
        return sales_repo.list_sales(uow, start, end, channel, status, delivery_status, customer_id, search)


@require_role(*ROLES_VIEW)
def get_sale(sale_id: int) -> dict:
    with read() as uow:
        sale = sales_repo.get_sale(uow, sale_id)
        sale["items"] = sales_repo.sale_items(uow, sale_id)
        sale["batches"] = sales_repo.sold_batches(uow, sale_id)
        sale["receivables"] = sales_repo.receivables(uow, sale_id, fmt.today())
        sale["returns"] = sales_repo.returns_of_sale(uow, sale_id)
        return sale


@require_role(*ROLES_VIEW)
def find_sale(number_or_id: str) -> int | None:
    value = (number_or_id or "").strip()
    if not value:
        return None
    with read() as uow:
        if value.isdigit():
            row = uow.one("select id from sale where id = :id", id=int(value))
        else:
            row = sales_repo.find_sale_by_number(uow, value)
        return row["id"] if row else None


@require_role(*ROLES_VIEW)
def list_returns(start: date, end: date) -> list[dict]:
    with read() as uow:
        return sales_repo.list_returns(uow, start, end)


@require_role(*ROLES_VIEW)
def customer_history(customer_id: int, limit: int = 20) -> list[dict]:
    with read() as uow:
        return sales_repo.customer_sales(uow, customer_id, limit)
