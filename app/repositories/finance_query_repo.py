"""Read-side SQL for the finance screens (lists, summaries, cash flow).

"Today" always comes from the application clock (``fmt.today()``) as ``:today``; the
situation (open/overdue) is recomputed here instead of relying on the view's current_date.
"""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork

_SITUATION = """case when v.status = 'open' and v.due_date < :today then 'overdue' else v.status end"""
_DAYS = """case when v.status = 'open' and v.due_date < :today then cast(:today as date) - v.due_date else 0 end"""


def _situation_clause(situation: str | None, settled: str) -> str:
    if situation in (None, "all"):
        return "true"
    if situation == "open":
        return "t.sit in ('open', 'overdue')"
    if situation == "settled":
        return f"t.sit = '{settled}'"
    if situation in ("overdue", "canceled"):
        return f"t.sit = '{situation}'"
    return "true"


def _finish(rows: list[dict]) -> list[dict]:
    for r in rows:
        r["situation"] = r.pop("sit")
        r["days_overdue"] = r.pop("late_days")
    return rows


def list_payables(uow: UnitOfWork, today: date, situation: str | None, due_start: date | None,
                  due_end: date | None, supplier_id: int | None, category_id: int | None,
                  source: str | None, search: str | None) -> list[dict]:
    rows = uow.all(
        f"""select * from (
              select v.*, {_SITUATION} as sit, {_DAYS} as late_days from v_accounts_payable v) t
            where {_situation_clause(situation, 'paid')}
              and (cast(:ds as date) is null or t.due_date >= :ds)
              and (cast(:de as date) is null or t.due_date <= :de)
              and (cast(:sid as bigint) is null or t.supplier_id = :sid)
              and (cast(:cid as bigint) is null or t.category_id = :cid)
              and (cast(:src as text) is null or t.source = :src)
              and (cast(:q as text) is null or t.description ilike :q or t.supplier ilike :q)
            order by case t.sit when 'overdue' then 0 when 'open' then 1 else 2 end, t.due_date, t.id""",
        today=today, ds=due_start, de=due_end, sid=supplier_id, cid=category_id, src=source,
        q=f"%{search}%" if search else None,
    )
    return _finish(rows)


def list_receivables(uow: UnitOfWork, today: date, situation: str | None, due_start: date | None,
                     due_end: date | None, customer_id: int | None, category_id: int | None,
                     source: str | None, search: str | None) -> list[dict]:
    rows = uow.all(
        f"""select * from (
              select v.*, {_SITUATION} as sit, {_DAYS} as late_days from v_accounts_receivable v) t
            where {_situation_clause(situation, 'received')}
              and (cast(:ds as date) is null or t.due_date >= :ds)
              and (cast(:de as date) is null or t.due_date <= :de)
              and (cast(:cust as bigint) is null or t.customer_id = :cust)
              and (cast(:cid as bigint) is null or t.category_id = :cid)
              and (cast(:src as text) is null or t.source = :src)
              and (cast(:q as text) is null or t.description ilike :q or t.customer ilike :q
                   or t.sale_number ilike :q)
            order by case t.sit when 'overdue' then 0 when 'open' then 1 else 2 end, t.due_date, t.id""",
        today=today, ds=due_start, de=due_end, cust=customer_id, cid=category_id, src=source,
        q=f"%{search}%" if search else None,
    )
    return _finish(rows)


def _summary(uow: UnitOfWork, view: str, settled_amount: str, settled_on: str, today: date) -> dict:
    return uow.one(
        f"""select
             coalesce(sum(net_amount) filter (where status = 'open' and due_date < :today), 0) as overdue_amount,
             count(*) filter (where status = 'open' and due_date < :today) as overdue_count,
             coalesce(sum(net_amount) filter (where status = 'open' and due_date = :today), 0) as due_today_amount,
             count(*) filter (where status = 'open' and due_date = :today) as due_today_count,
             coalesce(sum(net_amount) filter (where status = 'open' and due_date > :today
                                              and due_date <= cast(:today as date) + 7), 0) as next7_amount,
             count(*) filter (where status = 'open' and due_date > :today
                              and due_date <= cast(:today as date) + 7) as next7_count,
             coalesce(sum({settled_amount}) filter (where {settled_on} >= cast(date_trunc('month', cast(:today as date)) as date)
                                                    and {settled_on} <= :today), 0) as settled_month_amount,
             coalesce(sum(net_amount) filter (where status = 'open'), 0) as open_amount
           from {view}""",
        today=today,
    )


def summary_payables(uow: UnitOfWork, today: date) -> dict:
    return _summary(uow, "v_accounts_payable", "amount_paid", "paid_on", today)


def summary_receivables(uow: UnitOfWork, today: date) -> dict:
    return _summary(uow, "v_accounts_receivable", "amount_received", "received_on", today)


def payable_entries(uow: UnitOfWork, payable_id: int) -> list[dict]:
    return uow.all(
        """select fe.*, fa.name as account_name from financial_entry fe
           join financial_account fa on fa.id = fe.financial_account_id
           where fe.account_payable_id = :id order by fe.id""", id=payable_id)


def receivable_entries(uow: UnitOfWork, receivable_id: int) -> list[dict]:
    return uow.all(
        """select fe.*, fa.name as account_name from financial_entry fe
           join financial_account fa on fa.id = fe.financial_account_id
           where fe.account_receivable_id = :id order by fe.id""", id=receivable_id)


def account_balances(uow: UnitOfWork) -> list[dict]:
    return uow.all(
        """select b.*, fa.opening_balance_date from v_financial_account_balance b
           join financial_account fa on fa.id = b.financial_account_id
           where b.active order by b.type, b.name""")


def balance_before(uow: UnitOfWork, start: date, account_id: int | None):
    return uow.scalar(
        """select coalesce(sum(fa.opening_balance), 0)
                  + coalesce((select sum(case when fe.type = 'inflow' then fe.amount else -fe.amount end)
                              from financial_entry fe
                              where fe.entry_date < :s
                                and (cast(:aid as bigint) is null or fe.financial_account_id = :aid)), 0)
           from financial_account fa
           where (cast(:aid as bigint) is null or fa.id = :aid)""",
        s=start, aid=account_id,
    )


def realized_by_bucket(uow: UnitOfWork, start: date, end: date, account_id: int | None, grouping: str) -> list[dict]:
    return uow.all(
        """select cast(date_trunc(:g, entry_date) as date) as bucket,
                  coalesce(sum(amount) filter (where type = 'inflow'), 0) as inflows,
                  coalesce(sum(amount) filter (where type = 'outflow'), 0) as outflows
           from financial_entry
           where entry_date between :s and :e
             -- consolidated view ignores transfers (they cancel out); a single account shows them
             and ((cast(:aid as bigint) is null and source <> 'transfer') or financial_account_id = :aid)
           group by 1 order by 1""",
        g=grouping, s=start, e=end, aid=account_id,
    )


def forecast_by_bucket(uow: UnitOfWork, today: date, end: date, grouping: str, start: date | None = None) -> list[dict]:
    """Open titles due up to ``end``; overdue ones (and those before ``start``) go to the first forecast date."""
    return uow.all(
        """with titles as (
             select greatest(due_date, cast(:first as date)) as d, amount - deducted_amount as amount,
                    'inflow' as kind
               from account_receivable where status = 'open' and due_date <= :e
             union all
             select greatest(due_date, cast(:first as date)), amount, 'outflow'
               from account_payable where status = 'open' and due_date <= :e
           )
           select cast(date_trunc(:g, d) as date) as bucket,
                  coalesce(sum(amount) filter (where kind = 'inflow'), 0) as inflows,
                  coalesce(sum(amount) filter (where kind = 'outflow'), 0) as outflows
           from titles
           group by 1 order by 1""",
        first=max(today, start) if start else today, e=end, g=grouping,
    )


def realized_by_category(uow: UnitOfWork, start: date, end: date, account_id: int | None) -> list[dict]:
    return uow.all(
        """select coalesce(fc.name, 'Sem categoria') as category, fc.group_name, fe.type,
                  sum(fe.amount) as amount
           from financial_entry fe
           left join financial_category fc on fc.id = fe.category_id
           where fe.entry_date between :s and :e
             and ((cast(:aid as bigint) is null and fe.source <> 'transfer') or fe.financial_account_id = :aid)
           group by fc.name, fc.group_name, fe.type
           order by fe.type, sum(fe.amount) desc""",
        s=start, e=end, aid=account_id,
    )
