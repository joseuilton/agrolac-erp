"""SQL for vehicles, drivers and routes."""

from __future__ import annotations

from app.core.db import UnitOfWork

VEHICLE_REFERENCES = [("trip", "vehicle_id")]
DRIVER_REFERENCES = [("trip", "driver_id")]
ROUTE_REFERENCES = [("trip", "route_id"), ("customer", "route_id"), ("supplier", "route_id")]


def list_vehicles(uow: UnitOfWork, active: bool | None) -> list[dict]:
    return uow.all(
        """select v.*, (select count(*) from trip t where t.vehicle_id = v.id) as trips_count
           from vehicle v where (cast(:act as boolean) is null or v.active = :act) order by v.plate""",
        act=active,
    )


def list_drivers(uow: UnitOfWork, active: bool | None) -> list[dict]:
    return uow.all(
        """select d.*, (select count(*) from trip t where t.driver_id = d.id) as trips_count
           from driver d where (cast(:act as boolean) is null or d.active = :act) order by d.name""",
        act=active,
    )


def list_routes(uow: UnitOfWork, type_: str | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select r.*,
                  (select count(*) from customer c where c.route_id = r.id and c.active) as customers_count,
                  (select count(*) from supplier s where s.route_id = r.id and s.active) as suppliers_count,
                  (select count(*) from trip t where t.route_id = r.id) as trips_count
           from route r
           where (cast(:t as text) is null or r.type = :t)
             and (cast(:act as boolean) is null or r.active = :act)
           order by r.type, r.name""",
        t=type_,
        act=active,
    )


def route_in_use(uow: UnitOfWork, route_id: int) -> bool:
    return bool(uow.scalar(
        """select 1 where exists (select 1 from trip where route_id = :id)
              or exists (select 1 from customer where route_id = :id)
              or exists (select 1 from supplier where route_id = :id)""",
        id=route_id,
    ))
