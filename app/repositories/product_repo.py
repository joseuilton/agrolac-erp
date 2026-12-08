"""SQL for products."""

from __future__ import annotations

from app.core.db import UnitOfWork

REFERENCES = [
    ("stock_movement", "product_id"),
    ("purchase_item", "product_id"),
    ("sale_item", "product_id"),
    ("recipe", "product_id"),
    ("recipe", "raw_material_id"),
    ("recipe", "by_product_id"),
    ("recipe_item", "input_id"),
    ("batch", "product_id"),
    ("production_order", "product_id"),
    ("production_consumption", "product_id"),
]


def list_products(uow: UnitOfWork, search: str | None, category: str | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select p.*, coalesce(s.balance, 0) as balance
           from product p left join v_product_stock s on s.product_id = p.id
           where (cast(:q as text) is null or p.name ilike :q or p.code ilike :q)
             and (cast(:c as text) is null or p.category = :c)
             and (cast(:act as boolean) is null or p.active = :act)
           order by p.name""",
        q=f"%{search}%" if search else None,
        c=category,
        act=active,
    )


def has_movements(uow: UnitOfWork, product_id: int) -> bool:
    return bool(uow.scalar("select 1 from stock_movement where product_id = :id limit 1", id=product_id))
