"""SQL for customers."""

from __future__ import annotations

from app.core.db import UnitOfWork

# Tables that reference a customer (used by RN04 remove/deactivate)
REFERENCES = [("sale", "customer_id"), ("account_receivable", "customer_id")]


def list_customers(uow: UnitOfWork, search: str | None, type_: str | None, city: str | None,
                   route_id: int | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select c.*, r.name as route_name
           from customer c left join route r on r.id = c.route_id
           where (cast(:q as text) is null or c.name ilike :q or c.trade_name ilike :q
                  or c.document ilike :q or c.phone ilike :q)
             and (cast(:t as text) is null or c.type = :t)
             and (cast(:city as text) is null or c.city = :city)
             and (cast(:rid as bigint) is null or c.route_id = :rid)
             and (cast(:act as boolean) is null or c.active = :act)
           order by c.id = 1 desc, c.name""",
        q=f"%{search}%" if search else None,
        t=type_,
        city=city,
        rid=route_id,
        act=active,
    )


def cities(uow: UnitOfWork) -> list[str]:
    return [r["city"] for r in uow.all("select distinct city from customer order by city")]


def credit_position(uow: UnitOfWork, customer_id: int, tolerance_days: int, today) -> dict:
    return uow.one(
        """select c.id, c.name, c.credit_limit,
                  coalesce(sum(ar.amount - ar.deducted_amount) filter (where ar.status = 'open'), 0) as open_amount,
                  coalesce(sum(ar.amount - ar.deducted_amount)
                           filter (where ar.status = 'open' and ar.due_date < :today), 0) as overdue_amount,
                  coalesce(max(cast(:today as date) - ar.due_date)
                           filter (where ar.status = 'open' and ar.due_date < :today), 0) as max_days_overdue,
                  count(*) filter (where ar.status = 'open' and ar.due_date < cast(:today as date) - :tol) as blocking_titles
           from customer c
           left join account_receivable ar on ar.customer_id = c.id
           where c.id = :id
           group by c.id""",
        id=customer_id,
        tol=tolerance_days,
        today=today,
    )


def purchase_history(uow: UnitOfWork, customer_id: int) -> dict:
    return uow.one(
        """select count(*) as sales_count,
                  coalesce(sum(total), 0) as total_amount,
                  coalesce(avg(total), 0) as avg_ticket,
                  max(invoiced_at) as last_purchase
           from sale where customer_id = :id and status = 'invoiced'""",
        id=customer_id,
    )
