"""SQL for suppliers (milk producers, milk suppliers, inputs, services)."""

from __future__ import annotations

from app.core.db import UnitOfWork

REFERENCES = [
    ("milk_receipt", "supplier_id"),
    ("purchase", "supplier_id"),
    ("producer_settlement", "supplier_id"),
    ("account_payable", "supplier_id"),
]


def list_suppliers(uow: UnitOfWork, search: str | None, type_: str | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select s.*, r.name as route_name,
                  coalesce((select sum(mr.liters) from milk_receipt mr
                            where mr.supplier_id = s.id and mr.status = 'approved'
                              and mr.reference_date >= date_trunc('month', current_date)), 0) as liters_month
           from supplier s left join route r on r.id = s.route_id
           where (cast(:q as text) is null or s.name ilike :q or s.document ilike :q
                  or s.phone ilike :q or s.city ilike :q)
             and (cast(:t as text) is null or s.type = :t)
             and (cast(:act as boolean) is null or s.active = :act)
           order by s.name""",
        q=f"%{search}%" if search else None,
        t=type_,
        act=active,
    )
