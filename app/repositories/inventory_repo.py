"""SQL for inventory queries (balances, ledger, alerts)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from app.core.db import UnitOfWork
from app.core.fmt import TZ


def balances(uow: UnitOfWork, categories: list[str] | None, search: str | None, only_below_min: bool,
             today: date) -> list[dict]:
    since = datetime.combine(today - timedelta(days=30), time.min, tzinfo=TZ)
    return uow.all(
        """select v.*, coalesce(s.sold_30d, 0) as sold_30d,
                  case when coalesce(s.sold_30d, 0) > 0 then v.balance / (s.sold_30d / 30.0) end as coverage_days,
                  coalesce(b.batches, 0) as batches_with_balance
           from v_product_stock v
           left join (
               select product_id, sum(-quantity) as sold_30d
               from stock_movement
               where (type = 'sale' or (type = 'reversal' and sale_item_id is not null))
                 and moved_at >= :since
               group by product_id
           ) s on s.product_id = v.product_id
           left join (
               select product_id, count(*) as batches from v_batch_stock where balance > 0 group by product_id
           ) b on b.product_id = v.product_id
           where v.active
             and (cast(:cats as text[]) is null or v.category = any(cast(:cats as text[])))
             and (cast(:q as text) is null or v.name ilike :q or v.code ilike :q)
             and (not :below or v.balance < v.min_stock)
           order by v.below_min desc, v.name""",
        cats=categories,
        q=f"%{search}%" if search else None,
        below=only_below_min,
        since=since,
    )


def batch_balances(uow: UnitOfWork, product_id: int | None, statuses: list[str] | None,
                   only_with_balance: bool, today: date) -> list[dict]:
    return uow.all(
        """select v.*, (v.expires_on - cast(:today as date)) as days_left
           from v_batch_stock v
           where (cast(:pid as bigint) is null or v.product_id = :pid)
             and (cast(:st as text[]) is null or v.status = any(cast(:st as text[])))
             and (not :bal or v.balance > 0)
           order by v.expires_on, v.batch_id""",
        pid=product_id,
        st=statuses,
        bal=only_with_balance,
        today=today,
    )


def ledger(uow: UnitOfWork, product_id: int, start: date, end: date, type_: str | None, limit: int) -> list[dict]:
    return uow.all(
        """select * from v_stock_ledger
           where product_id = :pid
             and moved_at >= :d1 and moved_at < :d2
             and (cast(:t as text) is null or type = :t)
           order by moved_at desc, id desc
           limit :lim""",
        pid=product_id,
        d1=datetime.combine(start, time.min, tzinfo=TZ),
        d2=datetime.combine(end + timedelta(days=1), time.min, tzinfo=TZ),
        t=type_,
        lim=limit,
    )


def below_min(uow: UnitOfWork) -> list[dict]:
    return uow.all(
        """select product_id, code, name, unit, category, balance, min_stock
           from v_product_stock where active and min_stock > 0 and balance < min_stock
           order by name"""
    )


def expiring(uow: UnitOfWork, today: date, days: int) -> list[dict]:
    return uow.all(
        """select v.*, (v.expires_on - cast(:today as date)) as days_left from v_batch_stock v
           where v.status = 'active' and v.balance > 0
             and v.expires_on >= :today and v.expires_on <= cast(:today as date) + :days
           order by v.expires_on""",
        today=today,
        days=days,
    )


def expired_with_balance(uow: UnitOfWork, today: date) -> list[dict]:
    return uow.all(
        """select v.*, (v.expires_on - cast(:today as date)) as days_left from v_batch_stock v
           where v.balance > 0 and (v.status = 'expired' or v.expires_on < :today)
           order by v.expires_on""",
        today=today,
    )
