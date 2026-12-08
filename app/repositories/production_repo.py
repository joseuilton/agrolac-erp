"""SQL for recipes (read side), production orders, consumptions, batches and traceability."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.core.db import UnitOfWork

_RECIPE_SELECT = """
    select r.*, p.name as product_name, p.unit as product_unit, p.code as product_code,
           p.shelf_life_days as product_shelf_life_days,
           rm.name as raw_material_name, rm.unit as raw_material_unit, rm.tracks_batch as raw_material_tracks_batch,
           rm.average_cost as raw_material_average_cost,
           bp.name as by_product_name, bp.unit as by_product_unit, bp.shelf_life_days as by_product_shelf_life_days,
           bp.code as by_product_code
    from recipe r
    join product p on p.id = r.product_id
    join product rm on rm.id = r.raw_material_id
    left join product bp on bp.id = r.by_product_id
"""


def get_recipe(uow: UnitOfWork, recipe_id: int) -> dict:
    return uow.one_or_404(_RECIPE_SELECT + " where r.id = :id", "Ficha técnica não encontrada.", id=recipe_id)


def active_recipe(uow: UnitOfWork, product_id: int) -> dict | None:
    return uow.one(_RECIPE_SELECT + " where r.product_id = :pid and r.active", pid=product_id)


def recipe_items(uow: UnitOfWork, recipe_id: int) -> list[dict]:
    return uow.all(
        """select ri.input_id as product_id, ri.quantity, p.name, p.unit, p.tracks_batch, p.average_cost
           from recipe_item ri join product p on p.id = ri.input_id
           where ri.recipe_id = :id order by p.name""",
        id=recipe_id,
    )


_ORDER_SELECT = """
    select po.*, p.name as product_name, p.unit as product_unit, p.code as product_code,
           rm.name as raw_material_name, rm.unit as raw_material_unit,
           bp.name as by_product_name, bp.unit as by_product_unit, r.by_product_id,
           r.version as recipe_version,
           r.base_quantity / r.expected_yield as expected_ratio,
           case when po.produced_qty is not null and po.expected_qty > 0
                then round((po.produced_qty - po.expected_qty) / po.expected_qty * 100, 2) end as deviation_pct
    from production_order po
    join product p on p.id = po.product_id
    join recipe r on r.id = po.recipe_id
    join product rm on rm.id = r.raw_material_id
    left join product bp on bp.id = r.by_product_id
"""


def get_order(uow: UnitOfWork, po_id: int, lock: bool = False) -> dict:
    if lock:
        uow.one_or_404("select id from production_order where id = :id for update",
                       "Ordem de produção não encontrada.", id=po_id)
    return uow.one_or_404(_ORDER_SELECT + " where po.id = :id", "Ordem de produção não encontrada.", id=po_id)


def list_orders(uow: UnitOfWork, statuses: list[str] | None, product_id: int | None,
                start: date | None, end: date | None, completed_on: date | None) -> list[dict]:
    return uow.all(
        _ORDER_SELECT
        + """ where (cast(:st as text[]) is null or po.status = any(cast(:st as text[])))
                and (cast(:pid as bigint) is null or po.product_id = :pid)
                and (cast(:d1 as date) is null or po.planned_date >= :d1)
                and (cast(:d2 as date) is null or po.planned_date <= :d2)
                and (cast(:dc as date) is null
                     or cast(po.completed_at at time zone 'America/Recife' as date) = :dc)
              order by po.planned_date desc, po.id desc""",
        st=statuses,
        pid=product_id,
        d1=start,
        d2=end,
        dc=completed_on,
    )


def insert_consumption(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("production_consumption", data)


def consumptions(uow: UnitOfWork, po_id: int) -> list[dict]:
    return uow.all(
        """select pc.*, p.name as product_name, p.unit, b.code as batch_code,
                  sp.code as source_po_code
           from production_consumption pc
           join product p on p.id = pc.product_id
           left join batch b on b.id = pc.batch_id
           left join production_order sp on sp.id = b.production_order_id
           where pc.production_order_id = :id order by pc.id""",
        id=po_id,
    )


def batches_of_order(uow: UnitOfWork, po_id: int) -> list[dict]:
    return uow.all(
        "select * from v_batch_stock where production_order_id = :id order by kind, batch_id", id=po_id
    )


def next_batch_sequence(uow: UnitOfWork, prefix: str, day: str) -> int:
    codes = uow.all("select code from batch where code like :p", p=f"{prefix}-{day}-%")
    seqs = []
    for row in codes:
        tail = row["code"].rsplit("-", 1)[-1]
        if tail.isdigit():
            seqs.append(int(tail))
    return (max(seqs) if seqs else 0) + 1


def insert_batch(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("batch", data)


def list_batches(uow: UnitOfWork, product_id: int | None, statuses: list[str] | None,
                 expires_within_days: int | None, only_with_balance: bool,
                 search: str | None = None, today: date | None = None) -> list[dict]:
    return uow.all(
        """select v.*, (v.expires_on - cast(:today as date)) as days_left, po.code as po_code
           from v_batch_stock v join production_order po on po.id = v.production_order_id
           where (cast(:pid as bigint) is null or v.product_id = :pid)
             and (cast(:st as text[]) is null or v.status = any(cast(:st as text[])))
             and (cast(:days as int) is null or v.expires_on - cast(:today as date) <= :days)
             and (not :bal or v.balance > 0)
             and (cast(:q as text) is null or v.code ilike :q or v.product ilike :q)
           order by v.expires_on, v.batch_id""",
        pid=product_id,
        st=statuses,
        days=expires_within_days,
        bal=only_with_balance,
        q=f"%{search}%" if search else None,
        today=today,
    )


def get_batch(uow: UnitOfWork, batch_id: int, today: date) -> dict:
    return uow.one_or_404(
        """select v.*, (v.expires_on - cast(:today as date)) as days_left, po.code as po_code, po.started_at, po.planned_date, po.raw_material_qty,
                  p.code as product_code
           from v_batch_stock v
           join production_order po on po.id = v.production_order_id
           join product p on p.id = v.product_id
           where v.batch_id = :id""",
        "Lote não encontrado.",
        id=batch_id,
        today=today,
    )


def milk_receipts_window(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """select mr.source, coalesce(s.name, 'Rebanho próprio') as supplier,
                  sum(mr.liters) as liters, count(*) as receipts,
                  min(mr.reference_date) as first_date, max(mr.reference_date) as last_date
           from milk_receipt mr left join supplier s on s.id = mr.supplier_id
           where mr.status = 'approved' and mr.reference_date between :d1 and :d2
           group by mr.source, s.name
           order by sum(mr.liters) desc""",
        d1=start,
        d2=end,
    )


def batch_sales(uow: UnitOfWork, batch_id: int) -> list[dict]:
    """Net quantity sold from a batch per sale (sale movements minus their reversals)."""
    return uow.all(
        """select s.id as sale_id, s.number, s.channel, s.invoiced_at, c.name as customer, c.city,
                  sum(-m.quantity) as quantity
           from stock_movement m
           join sale_item si on si.id = m.sale_item_id
           join sale s on s.id = si.sale_id
           join customer c on c.id = s.customer_id
           where m.batch_id = :b and m.type in ('sale', 'reversal')
           group by s.id, c.name, c.city
           having sum(-m.quantity) > 0
           order by s.invoiced_at""",
        b=batch_id,
    )


def batch_returns(uow: UnitOfWork, batch_id: int) -> list[dict]:
    return uow.all(
        """select sr.number, sr.returned_at, sr.reason, sri.quantity, sri.destination, s.number as sale_number,
                  c.name as customer
           from sale_return_item sri
           join sale_return sr on sr.id = sri.sale_return_id
           join sale s on s.id = sr.sale_id
           join customer c on c.id = s.customer_id
           where sri.batch_id = :b order by sr.returned_at""",
        b=batch_id,
    )


def batch_used_in_production(uow: UnitOfWork, batch_id: int) -> list[dict]:
    return uow.all(
        """select po.code, po.status, p.name as product, pc.consumed_qty
           from production_consumption pc
           join production_order po on po.id = pc.production_order_id
           join product p on p.id = po.product_id
           where pc.batch_id = :b order by po.id""",
        b=batch_id,
    )
