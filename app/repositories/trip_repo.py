"""SQL for trips (collection and delivery)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.db import UnitOfWork

_TRIP_SELECT = """
    select t.*, r.name as route_name, v.plate, v.description as vehicle_description,
           v.capacity_kg, v.capacity_liters, d.name as driver_name
    from trip t
    join route r on r.id = t.route_id
    join vehicle v on v.id = t.vehicle_id
    join driver d on d.id = t.driver_id
"""


def lock_trip(uow: UnitOfWork, trip_id: int) -> dict:
    return uow.one_or_404("select * from trip where id = :id for update", "Viagem não encontrada.", id=trip_id)


def get_trip(uow: UnitOfWork, trip_id: int) -> dict:
    return uow.one_or_404(_TRIP_SELECT + " where t.id = :id", "Viagem não encontrada.", id=trip_id)


def list_trips(uow: UnitOfWork, start: date | None, end: date | None, type_: str | None,
               statuses: list[str] | None) -> list[dict]:
    return uow.all(
        _TRIP_SELECT
        + """ where (cast(:start as date) is null or t.trip_date >= :start)
               and (cast(:end as date) is null or t.trip_date <= :end)
               and (cast(:tp as text) is null or t.type = :tp)
               and (cast(:st as text[]) is null or t.status = any(cast(:st as text[])))
             order by t.trip_date desc, t.id desc""",
        start=start, end=end, tp=type_, st=statuses,
    )


def busy_resources(uow: UnitOfWork, trip_date: date, vehicle_id: int, driver_id: int,
                   exclude_id: int | None = None) -> list[dict]:
    return uow.all(
        """select number, vehicle_id, driver_id from trip
           where trip_date = :d and status in ('planned', 'in_transit')
             and (vehicle_id = :v or driver_id = :dr)
             and (cast(:ex as bigint) is null or id <> :ex)""",
        d=trip_date, v=vehicle_id, dr=driver_id, ex=exclude_id,
    )


def trip_sales(uow: UnitOfWork, trip_id: int) -> list[dict]:
    return uow.all(
        """select s.id, s.number, s.status, s.delivery_status, s.total, s.delivered_at, s.payment_terms,
                  c.name as customer, c.trade_name, c.address, c.district, c.city, c.phone,
                  coalesce((select sum(si.quantity * p.unit_weight_kg) from sale_item si
                              join product p on p.id = si.product_id where si.sale_id = s.id), 0) as weight_kg,
                  (select string_agg(p.name || ': ' || si.quantity::text || ' ' || p.unit, '; ' order by p.name)
                     from sale_item si join product p on p.id = si.product_id
                    where si.sale_id = s.id) as items_summary
           from sale s join customer c on c.id = s.customer_id
           where s.trip_id = :id and s.status <> 'canceled'
           order by c.city, c.name, s.id""",
        id=trip_id,
    )


def trip_milk_receipts(uow: UnitOfWork, trip_id: int) -> list[dict]:
    return uow.all(
        """select mr.id, mr.received_at, mr.liters, mr.status, mr.rejection_reason, mr.total_amount,
                  su.name as supplier
           from milk_receipt mr left join supplier su on su.id = mr.supplier_id
           where mr.trip_id = :id and mr.status <> 'canceled'
           order by mr.received_at""",
        id=trip_id,
    )


def load_weight(uow: UnitOfWork, trip_id: int) -> Decimal:
    return uow.scalar(
        """select coalesce(sum(si.quantity * p.unit_weight_kg), 0)
           from sale s join sale_item si on si.sale_id = s.id join product p on p.id = si.product_id
           where s.trip_id = :id and s.status <> 'canceled'""",
        id=trip_id,
    )


def sale_weight(uow: UnitOfWork, sale_id: int) -> Decimal:
    return uow.scalar(
        """select coalesce(sum(si.quantity * p.unit_weight_kg), 0)
           from sale_item si join product p on p.id = si.product_id where si.sale_id = :id""",
        id=sale_id,
    )


def pending_deliveries(uow: UnitOfWork, route_id: int | None) -> list[dict]:
    """Invoiced wholesale sales waiting for a trip. Same-route customers first."""
    return uow.all(
        """select s.id, s.number, s.total, s.invoiced_at, c.name as customer, c.city, c.route_id,
                  r.name as route_name,
                  coalesce(c.route_id = cast(:rid as bigint), false) as same_route,
                  coalesce((select sum(si.quantity * p.unit_weight_kg) from sale_item si
                              join product p on p.id = si.product_id where si.sale_id = s.id), 0) as weight_kg
           from sale s
           join customer c on c.id = s.customer_id
           left join route r on r.id = c.route_id
           where s.channel = 'wholesale' and s.status = 'invoiced' and s.delivery_status = 'pending'
             and s.trip_id is null
           order by same_route desc, s.invoiced_at""",
        rid=route_id,
    )
