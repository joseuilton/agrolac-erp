"""SQL for recipes (fichas técnicas)."""

from __future__ import annotations

from app.core.db import UnitOfWork


def list_recipes(uow: UnitOfWork, product_id: int | None, only_active: bool) -> list[dict]:
    return uow.all(
        """select r.*, p.name as product, p.unit as product_unit, p.code as product_code,
                  rm.name as raw_material, rm.unit as raw_material_unit,
                  bp.name as by_product, bp.unit as by_product_unit,
                  (select count(*) from recipe_item ri where ri.recipe_id = r.id) as items_count,
                  (select count(*) from production_order po where po.recipe_id = r.id) as orders_count
           from recipe r
           join product p on p.id = r.product_id
           join product rm on rm.id = r.raw_material_id
           left join product bp on bp.id = r.by_product_id
           where (cast(:pid as bigint) is null or r.product_id = :pid)
             and (not :only_active or r.active)
           order by p.name, r.version desc""",
        pid=product_id,
        only_active=only_active,
    )


def get_recipe(uow: UnitOfWork, recipe_id: int) -> dict:
    return uow.one_or_404(
        """select r.*, p.name as product, p.unit as product_unit,
                  rm.name as raw_material, rm.unit as raw_material_unit,
                  bp.name as by_product, bp.unit as by_product_unit
           from recipe r
           join product p on p.id = r.product_id
           join product rm on rm.id = r.raw_material_id
           left join product bp on bp.id = r.by_product_id
           where r.id = :id""",
        "Ficha técnica não encontrada.",
        id=recipe_id,
    )


def recipe_items(uow: UnitOfWork, recipe_id: int) -> list[dict]:
    return uow.all(
        """select ri.id, ri.input_id, ri.quantity, p.name as input, p.unit, p.average_cost
           from recipe_item ri join product p on p.id = ri.input_id
           where ri.recipe_id = :id order by p.name""",
        id=recipe_id,
    )


def next_version(uow: UnitOfWork, product_id: int) -> int:
    return (uow.scalar("select coalesce(max(version), 0) from recipe where product_id = :p", p=product_id) or 0) + 1


def deactivate_product_recipes(uow: UnitOfWork, product_id: int) -> None:
    uow.execute("update recipe set active = false where product_id = :p and active", p=product_id)


def products_by_ids(uow: UnitOfWork, ids: list[int]) -> dict[int, dict]:
    rows = uow.all("select id, name, category, unit, active from product where id = any(:ids)", ids=ids)
    return {r["id"]: r for r in rows}
