"""SQL for stock (ledger ``stock_movement``, ``batch``, product balances)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.db import UnitOfWork

ORIGIN_COLUMNS = (
    "milk_receipt_id",
    "purchase_item_id",
    "production_order_id",
    "sale_item_id",
    "sale_return_item_id",
)


def lock_product(uow: UnitOfWork, product_id: int) -> dict:
    return uow.one_or_404(
        """select id, code, name, unit, category, tracks_batch, average_cost, shelf_life_days, active
           from product where id = :id for update""",
        "Produto não encontrado.",
        id=product_id,
    )


def get_product(uow: UnitOfWork, product_id: int) -> dict:
    return uow.one_or_404(
        """select id, code, name, unit, category, tracks_batch, average_cost, shelf_life_days,
                  wholesale_price, retail_price, unit_weight_kg, min_stock, active
           from product where id = :id""",
        "Produto não encontrado.",
        id=product_id,
    )


def product_balance(uow: UnitOfWork, product_id: int) -> Decimal:
    return uow.scalar(
        "select coalesce(sum(quantity), 0) from stock_movement where product_id = :id", id=product_id
    )


def products_balances(uow: UnitOfWork, product_ids: list[int]) -> dict[int, Decimal]:
    rows = uow.all(
        """select p.id, coalesce(sum(m.quantity), 0) as balance
           from product p left join stock_movement m on m.product_id = p.id
           where p.id = any(:ids) group by p.id""",
        ids=list(product_ids),
    )
    return {r["id"]: r["balance"] for r in rows}


def lock_batch(uow: UnitOfWork, batch_id: int) -> dict:
    return uow.one_or_404(
        """select id, code, product_id, expires_on, unit_cost, status, kind
           from batch where id = :id for update""",
        "Lote não encontrado.",
        id=batch_id,
    )


def batch_balance(uow: UnitOfWork, batch_id: int) -> Decimal:
    return uow.scalar(
        "select coalesce(sum(quantity), 0) from stock_movement where batch_id = :id", id=batch_id
    )


def set_batch_status(uow: UnitOfWork, batch_id: int, status: str) -> None:
    uow.execute("update batch set status = :s where id = :id", s=status, id=batch_id)


def update_average_cost(uow: UnitOfWork, product_id: int, cost: Decimal) -> None:
    uow.execute("update product set average_cost = :c where id = :id", c=cost, id=product_id)


def insert_movement(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("stock_movement", data)


def mark_expired_batches(uow: UnitOfWork, today, product_id: int | None = None) -> int:
    return uow.execute(
        """update batch set status = 'expired'
           where status = 'active' and expires_on < :today
             and (cast(:pid as bigint) is null or product_id = :pid)""",
        pid=product_id,
        today=today,
    )


def sellable_batches(uow: UnitOfWork, product_id: int, today) -> list[dict]:
    """Active, not expired, with balance > 0 — FEFO order (RN21/RN14)."""
    return uow.all(
        """select b.id, b.code, b.expires_on, b.unit_cost, coalesce(sum(m.quantity), 0) as balance
           from batch b left join stock_movement m on m.batch_id = b.id
           where b.product_id = :pid and b.status = 'active' and b.expires_on >= :today
           group by b.id
           having coalesce(sum(m.quantity), 0) > 0
           order by b.expires_on, b.id""",
        pid=product_id,
        today=today,
    )


def sellable_balance(uow: UnitOfWork, product_id: int, today) -> Decimal:
    return sum((b["balance"] for b in sellable_batches(uow, product_id, today)), Decimal("0"))


def unreversed_movements(uow: UnitOfWork, column: str, value: int) -> list[dict]:
    """Non-reversal movements of an origin that were not reversed yet."""
    if column not in ORIGIN_COLUMNS:
        raise ValueError(f"invalid origin column {column}")
    return uow.all(
        f"""select m.* from stock_movement m
            where m.{column} = :v and m.type <> 'reversal'
              and not exists (select 1 from stock_movement r where r.reversed_movement_id = m.id)
            order by m.id""",
        v=value,
    )
