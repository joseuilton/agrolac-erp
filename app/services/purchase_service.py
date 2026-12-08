"""CMP-04..07 — purchases of production and herd inputs.

Financial classification: each item is classified by product category
(``production_input`` → PRODUCTION_INPUTS, ``herd_input`` → HERD_INPUTS). When an order
mixes both, the payables are generated per category (each category split in the same
number of installments), so the BI sees herd costs separately (custo do leite próprio).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import purchase_repo
from app.schemas.purchasing import PurchaseOrderIn, ReceiveItemAdjustIn
from app.services import finance_core, stock_core

ROLES = ("manager", "production", "finance")
PURCHASABLE = ("production_input", "herd_input")
CATEGORY_CODE = {"production_input": "PRODUCTION_INPUTS", "herd_input": "HERD_INPUTS"}


def _prepare(uow: UnitOfWork, data: dict) -> tuple[PurchaseOrderIn, list[dict], Decimal]:
    dto = validate(PurchaseOrderIn, data)
    check_operation_date(dto.order_date, label="Data do pedido")
    if dto.expected_date and dto.expected_date < dto.order_date:
        raise ValidationError("A previsão de entrega não pode ser anterior ao pedido.")
    supplier = purchase_repo.get_supplier(uow, dto.supplier_id)
    if not supplier["active"]:
        raise BusinessRuleError("RN04", f"{supplier['name']} está inativo.")
    if supplier["type"] not in ("inputs", "services"):
        raise ValidationError("Escolha um fornecedor de insumos ou serviços.")
    ids = [i.product_id for i in dto.items]
    if len(set(ids)) != len(ids):
        raise ValidationError("Há produtos repetidos no pedido. Junte as quantidades em uma linha.")
    products = {p["id"]: p for p in purchase_repo.products_by_ids(uow, ids)}
    items, total = [], Decimal("0")
    for it in dto.items:
        p = products.get(it.product_id)
        if p is None or not p["active"]:
            raise ValidationError("Produto inexistente ou inativo no pedido.")
        if p["category"] not in PURCHASABLE:
            raise ValidationError(f"{p['name']} não é um insumo comprável (leite entra pela Recepção de leite).")
        qty, cost = fmt.quantity(it.quantity), fmt.to_decimal(it.unit_cost, 4)
        subtotal = fmt.money(qty * cost)
        items.append({"product_id": it.product_id, "quantity": qty, "unit_cost": cost, "subtotal": subtotal})
        total += subtotal
    if dto.payment_terms == "cash" and dto.installments != 1:
        raise ValidationError("Compra à vista tem apenas 1 parcela.")
    return dto, items, total


@require_role(*ROLES)
def create_order(data: dict) -> dict:
    """CMP-04 — purchase order (no stock/financial effect yet). Returns {id, number}."""
    with UnitOfWork() as uow:
        dto, items, total = _prepare(uow, data)
        number = uow.next_number("CP")
        purchase_id = uow.insert("purchase", {
            "number": number,
            "supplier_id": dto.supplier_id,
            "order_date": dto.order_date,
            "expected_date": dto.expected_date,
            "status": "ordered",
            "payment_terms": dto.payment_terms,
            "installments": dto.installments,
            "total_amount": total,
            "notes": dto.notes,
            "created_by": current_user_id(),
        })
        for item in items:
            purchase_repo.insert_item(uow, {"purchase_id": purchase_id, **item})
        audit.log(uow, "create", "purchase", purchase_id, {"number": number, "total": total})
        return {"id": purchase_id, "number": number}


@require_role(*ROLES)
def update_order(purchase_id: int, data: dict) -> None:
    """CMP-05 — edit an order still in 'ordered' status (items are replaced)."""
    with UnitOfWork() as uow:
        purchase = purchase_repo.lock_purchase(uow, purchase_id)
        if purchase["status"] != "ordered":
            raise BusinessRuleError("RN03", "Só é possível editar compras com status Pedido.")
        dto, items, total = _prepare(uow, data)
        uow.update("purchase", purchase_id, {
            "supplier_id": dto.supplier_id,
            "order_date": dto.order_date,
            "expected_date": dto.expected_date,
            "payment_terms": dto.payment_terms,
            "installments": dto.installments,
            "total_amount": total,
            "notes": dto.notes,
        })
        purchase_repo.delete_items(uow, purchase_id)
        for item in items:
            purchase_repo.insert_item(uow, {"purchase_id": purchase_id, **item})
        audit.log(uow, "update", "purchase", purchase_id, {"total": {"before": purchase["total_amount"], "after": total}})


@require_role(*ROLES)
def receive(purchase_id: int, received_date: date, invoice_number: str | None = None,
            items_adjust: list[dict] | None = None, financial_account_id: int | None = None) -> dict:
    """CMP-06 — receive goods: stock entries (average cost RN18) and payables (RN31).

    ``items_adjust`` = [{purchase_item_id, quantity, unit_cost}] with what actually arrived.
    Cash purchases need ``financial_account_id`` (payment is posted immediately).
    """
    check_operation_date(received_date, label="Data de recebimento")
    adjustments = [validate(ReceiveItemAdjustIn, a) for a in (items_adjust or [])]
    with UnitOfWork() as uow:
        purchase = purchase_repo.lock_purchase(uow, purchase_id)
        if purchase["status"] != "ordered":
            raise BusinessRuleError("RN31", "Esta compra não está com status Pedido.")
        if received_date < purchase["order_date"]:
            raise ValidationError("A data de recebimento não pode ser anterior ao pedido.")
        if purchase["payment_terms"] == "cash" and not financial_account_id:
            raise ValidationError("Compra à vista: escolha a conta financeira de onde sai o pagamento.")

        items = purchase_repo.items(uow, purchase_id)
        by_id = {i["id"]: i for i in items}
        for adj in adjustments:
            item = by_id.get(adj.purchase_item_id)
            if item is None:
                raise ValidationError("Item de ajuste não pertence a esta compra.")
            qty, cost = fmt.quantity(adj.quantity), fmt.to_decimal(adj.unit_cost, 4)
            subtotal = fmt.money(qty * cost)
            purchase_repo.update_item(uow, item["id"], qty, cost, subtotal)
            item.update(quantity=qty, unit_cost=cost, subtotal=subtotal)

        moved_at = datetime.combine(received_date, fmt.now().timetz())
        total = Decimal("0")
        per_category: dict[str, Decimal] = defaultdict(Decimal)
        for item in sorted(items, key=lambda i: i["product_id"]):
            stock_core.add_movement(
                uow,
                product_id=item["product_id"],
                type="purchase_receipt",
                quantity=item["quantity"],
                unit_cost=item["unit_cost"],
                update_average_cost=True,
                moved_at=moved_at,
                purchase_item_id=item["id"],
            )
            total += item["subtotal"]
            per_category[CATEGORY_CODE.get(item["category"], "PRODUCTION_INPUTS")] += item["subtotal"]

        supplier = purchase_repo.get_supplier(uow, purchase["supplier_id"])
        interval = settings.get_int("purchase.installment_interval_days", 30, uow=uow)
        count = purchase["installments"] if purchase["payment_terms"] == "installments" else 1
        payable_ids = []
        for code, amount in per_category.items():
            if amount <= 0:
                continue
            parts = finance_core.split_installments(amount, count)
            if purchase["payment_terms"] == "installments":
                dues = finance_core.installment_dates(received_date + timedelta(days=interval), count, interval)
            else:
                dues = [received_date]
            for n, (part, due) in enumerate(zip(parts, dues), start=1):
                if part <= 0:
                    continue
                ap_id = finance_core.create_payable(
                    uow,
                    description=f"Compra {purchase['number']} – {supplier['name']}"
                                + (f" ({n}/{count})" if count > 1 else ""),
                    amount=part,
                    due_date=due,
                    source="purchase",
                    category_code=code,
                    supplier_id=purchase["supplier_id"],
                    issue_date=received_date,
                    installment=n,
                    total_installments=count,
                    purchase_id=purchase_id,
                )
                payable_ids.append(ap_id)
                if purchase["payment_terms"] == "cash":
                    finance_core.settle_payable(uow, ap_id, received_date, financial_account_id)

        uow.update("purchase", purchase_id, {
            "status": "received",
            "received_date": received_date,
            "invoice_number": invoice_number or purchase["invoice_number"],
            "total_amount": total,
            "financial_account_id": financial_account_id if purchase["payment_terms"] == "cash" else None,
        })
        audit.log(uow, "update", "purchase", purchase_id,
                  {"action": "receive", "total": total, "payables": payable_ids})
        return {"total": total, "payables": len(payable_ids)}


@require_role(*ROLES)
def cancel(purchase_id: int, reason: str) -> None:
    """CMP-07 — cancel an order, or a received purchase if stock and payables allow (RN31)."""
    if not reason or not reason.strip():
        raise ValidationError("Informe o motivo do cancelamento.")
    reason = reason.strip()
    with UnitOfWork() as uow:
        purchase = purchase_repo.lock_purchase(uow, purchase_id)
        if purchase["status"] == "canceled":
            raise BusinessRuleError("RN03", "Esta compra já está cancelada.")
        if purchase["status"] == "received":
            payables = purchase_repo.payables(uow, purchase_id)
            is_cash = purchase["payment_terms"] == "cash"
            if not is_cash and any(p["status"] == "paid" for p in payables):
                raise BusinessRuleError("RN31", "Há parcela paga desta compra. Estorne o pagamento no Financeiro "
                                                "antes de cancelar.")
            for item in purchase_repo.items(uow, purchase_id):
                try:
                    stock_core.reverse_origin(uow, "purchase_item_id", item["id"], f"Compra cancelada: {reason}",
                                              update_average_cost=True)
                except BusinessRuleError as exc:
                    raise BusinessRuleError(
                        "RN31", f"Não é possível cancelar: parte de {item['product_name']} já foi consumida. "
                                + exc.message) from None
            for p in payables:
                if p["status"] == "paid":  # cash purchase paid on receipt → reverse payment
                    finance_core.reverse_settlement(uow, "payable", p["id"], f"Compra cancelada: {reason}")
                finance_core.cancel_title(uow, "payable", p["id"], f"Compra cancelada: {reason}")
        uow.update("purchase", purchase_id, {
            "status": "canceled", "canceled_at": fmt.now(), "canceled_by": current_user_id(),
            "cancel_reason": reason,
        })
        audit.log(uow, "cancel", "purchase", purchase_id, {"reason": reason, "previous_status": purchase["status"]})


@require_role(*ROLES)
def list_purchases(start: date, end: date, supplier_id: int | None = None, status: str | None = None) -> list[dict]:
    with read() as uow:
        return purchase_repo.list_purchases(uow, start, end, supplier_id, status)


@require_role(*ROLES)
def get_purchase(purchase_id: int) -> dict:
    """Purchase header + items + payables."""
    with read() as uow:
        purchase = purchase_repo.get_purchase(uow, purchase_id)
        purchase["items"] = purchase_repo.items(uow, purchase_id)
        purchase["payables"] = purchase_repo.payables(uow, purchase_id)
        return purchase


@require_role(*ROLES)
def suggest_below_min() -> list[dict]:
    """Inputs below minimum stock with a suggested quantity (2 × min − balance)."""
    with read() as uow:
        return purchase_repo.below_min(uow)
