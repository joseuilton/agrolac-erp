"""Shared stock operations used by every module (not exposed as endpoints).

* ``add_movement``      — the only way to change stock (ledger, D1). Enforces RN19
                          (never negative), RN18 (weighted average cost) and batch status.
* ``allocate_fefo``     — picks batches by earliest expiry (RN21/RN14).
* ``reverse_origin``    — reversal movements for cancellations (RN03).
* ``refresh_expired``   — marks expired batches (RN20).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core import fmt
from app.core.auth import current_user_id
from app.core.db import UnitOfWork
from app.core.errors import BusinessRuleError
from app.repositories import stock_repo

ZERO = Decimal("0")


@dataclass
class Allocation:
    batch_id: int
    batch_code: str
    quantity: Decimal
    unit_cost: Decimal
    expires_on: object


def add_movement(
    uow: UnitOfWork,
    *,
    product_id: int,
    type: str,
    quantity,
    unit_cost=None,
    batch_id: int | None = None,
    reason: str | None = None,
    reversed_movement_id: int | None = None,
    update_average_cost: bool = False,
    moved_at: datetime | None = None,
    **origin,
) -> int:
    """Insert a stock movement. ``quantity`` is signed (+ in, − out).

    ``origin`` accepts one of: milk_receipt_id, purchase_item_id, production_order_id,
    sale_item_id, sale_return_item_id.
    """
    quantity = fmt.quantity(quantity)
    if quantity == 0:
        raise BusinessRuleError("RN19", "Quantidade da movimentação não pode ser zero.")

    product = stock_repo.lock_product(uow, product_id)
    if product["tracks_batch"] and batch_id is None:
        raise BusinessRuleError("RN19", f"{product['name']} é controlado por lote: informe o lote.")
    if not product["tracks_batch"] and batch_id is not None:
        batch_id = None

    balance = stock_repo.product_balance(uow, product_id)
    new_balance = balance + quantity
    unit = product["unit"]
    if new_balance < 0:
        raise BusinessRuleError(
            "RN19",
            f"Estoque insuficiente de {product['name']}: saldo {fmt.qty(balance, unit)}, "
            f"necessário {fmt.qty(-quantity, unit)}.",
        )

    batch = None
    if batch_id is not None:
        batch = stock_repo.lock_batch(uow, batch_id)
        if batch["product_id"] != product_id:
            raise BusinessRuleError("RN19", "O lote informado não pertence a este produto.")
        batch_bal = stock_repo.batch_balance(uow, batch_id)
        if batch_bal + quantity < 0:
            raise BusinessRuleError(
                "RN19",
                f"Saldo insuficiente no lote {batch['code']}: saldo {fmt.qty(batch_bal, unit)}, "
                f"necessário {fmt.qty(-quantity, unit)}.",
            )

    if unit_cost is None:
        unit_cost = batch["unit_cost"] if batch else product["average_cost"]
    unit_cost = fmt.to_decimal(unit_cost, 4)

    # RN18 — weighted average cost for items without batch
    if update_average_cost and not product["tracks_batch"]:
        avg = fmt.to_decimal(product["average_cost"])
        base = max(balance, ZERO)
        if quantity > 0:
            new_avg = (base * avg + quantity * unit_cost) / (base + quantity)
        elif new_balance > 0:
            new_avg = (base * avg + quantity * unit_cost) / new_balance
            new_avg = max(new_avg, ZERO)
        else:
            new_avg = avg
        stock_repo.update_average_cost(uow, product_id, fmt.to_decimal(new_avg, 4))

    data = {
        "product_id": product_id,
        "batch_id": batch_id,
        "type": type,
        "quantity": quantity,
        "unit_cost": unit_cost,
        "total_value": fmt.money(quantity * unit_cost),
        "balance_after": new_balance,
        "reason": reason,
        "reversed_movement_id": reversed_movement_id,
        "user_id": current_user_id(),
    }
    data["moved_at"] = moved_at or fmt.now()
    for key, value in origin.items():
        if key not in stock_repo.ORIGIN_COLUMNS:
            raise ValueError(f"invalid origin {key}")
        if value is not None:
            data[key] = value
    movement_id = stock_repo.insert_movement(uow, data)

    if batch_id is not None:
        refresh_batch_status(uow, batch_id, last_type=type)
    return movement_id


def refresh_batch_status(uow: UnitOfWork, batch_id: int, last_type: str | None = None) -> str:
    """Recompute batch status. A batch zeroed by a discard is 'discarded' (not 'depleted')."""
    batch = stock_repo.lock_batch(uow, batch_id)
    balance = stock_repo.batch_balance(uow, batch_id)
    expired = batch["expires_on"] < fmt.today()
    if balance <= 0:
        status = "discarded" if last_type == "discard" or batch["status"] == "discarded" else "depleted"
    else:
        status = "expired" if expired else "active"
    if status != batch["status"]:
        stock_repo.set_batch_status(uow, batch_id, status)
    return status


def refresh_expired(uow: UnitOfWork, product_id: int | None = None) -> int:
    """RN20 — idempotent. Called on login, dashboard, before sales and production."""
    return stock_repo.mark_expired_batches(uow, fmt.today(), product_id)


def allocate_fefo(uow: UnitOfWork, product_id: int, quantity) -> list[Allocation]:
    """Choose batches to cover ``quantity`` (earliest expiry first). Locks the batches."""
    quantity = fmt.quantity(quantity)
    refresh_expired(uow, product_id)
    product = stock_repo.get_product(uow, product_id)
    batches = stock_repo.sellable_batches(uow, product_id, fmt.today())
    for b in sorted(batches, key=lambda x: x["id"]):
        stock_repo.lock_batch(uow, b["id"])
    remaining = quantity
    allocations: list[Allocation] = []
    for b in batches:
        if remaining <= 0:
            break
        take = min(b["balance"], remaining)
        allocations.append(Allocation(b["id"], b["code"], take, b["unit_cost"], b["expires_on"]))
        remaining -= take
    if remaining > 0:
        available = quantity - remaining
        raise BusinessRuleError(
            "RN19",
            f"Estoque insuficiente de {product['name']}: disponível para venda "
            f"{fmt.qty(available, product['unit'])}, solicitado {fmt.qty(quantity, product['unit'])} "
            f"(faltam {fmt.qty(remaining, product['unit'])}).",
        )
    return allocations


def reverse_origin(
    uow: UnitOfWork,
    origin_column: str,
    origin_id: int,
    reason: str,
    update_average_cost: bool = False,
) -> list[int]:
    """Create inverse 'reversal' movements for every movement of an origin (same batch)."""
    created = []
    for mov in stock_repo.unreversed_movements(uow, origin_column, origin_id):
        created.append(
            add_movement(
                uow,
                product_id=mov["product_id"],
                type="reversal",
                quantity=-mov["quantity"],
                unit_cost=mov["unit_cost"],
                batch_id=mov["batch_id"],
                reason=reason,
                reversed_movement_id=mov["id"],
                update_average_cost=update_average_cost,
                **{origin_column: origin_id},
            )
        )
    return created


def balance(uow: UnitOfWork, product_id: int) -> Decimal:
    return stock_repo.product_balance(uow, product_id)


def sellable_balance(uow: UnitOfWork, product_id: int) -> Decimal:
    return stock_repo.sellable_balance(uow, product_id, fmt.today())
