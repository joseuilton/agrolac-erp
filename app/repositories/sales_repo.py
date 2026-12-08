"""SQL for sales, sale items, sale returns and their stock/financial traces."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.db import UnitOfWork


def lock_sale(uow: UnitOfWork, sale_id: int) -> dict:
    return uow.one_or_404("select * from sale where id = :id for update", "Venda não encontrada.", id=sale_id)


def get_sale(uow: UnitOfWork, sale_id: int) -> dict:
    return uow.one_or_404(
        """select s.*, c.name as customer, c.trade_name as customer_trade_name, c.document as customer_document,
                  c.address as customer_address, c.district as customer_district, c.city as customer_city,
                  c.state as customer_state, c.phone as customer_phone, c.type as customer_type,
                  c.route_id as customer_route_id,
                  t.number as trip_number, t.status as trip_status,
                  fa.name as financial_account, u.name as created_by_name
           from sale s
           join customer c on c.id = s.customer_id
           left join trip t on t.id = s.trip_id
           left join financial_account fa on fa.id = s.financial_account_id
           left join app_user u on u.id = s.created_by
           where s.id = :id""",
        "Venda não encontrada.",
        id=sale_id,
    )


def find_sale_by_number(uow: UnitOfWork, number: str) -> dict | None:
    return uow.one("select id from sale where upper(number) = upper(:n)", n=number.strip())


def sale_items(uow: UnitOfWork, sale_id: int) -> list[dict]:
    return uow.all(
        """select si.*, p.code, p.name as product, p.unit, p.unit_weight_kg
           from sale_item si join product p on p.id = si.product_id
           where si.sale_id = :id order by si.id""",
        id=sale_id,
    )


def delete_items(uow: UnitOfWork, sale_id: int) -> None:
    uow.execute("delete from sale_item where sale_id = :id", id=sale_id)


def list_sales(uow: UnitOfWork, start: date | None, end: date | None, channel: str | None, status: str | None,
               delivery_status: str | None, customer_id: int | None, search: str | None,
               limit: int = 500) -> list[dict]:
    return uow.all(
        """select s.id, s.number, s.channel, s.status, s.delivery_status, s.payment_terms, s.payment_method,
                  s.installments, s.term_days, s.ordered_at, s.invoiced_at, s.subtotal, s.discount_amount,
                  s.total, s.total_cost, s.trip_id, s.customer_id,
                  coalesce(s.invoiced_at, s.ordered_at) as ref_at,
                  c.name as customer, c.city, t.number as trip_number
           from sale s
           join customer c on c.id = s.customer_id
           left join trip t on t.id = s.trip_id
           where (cast(:start as date) is null or cast(coalesce(s.invoiced_at, s.ordered_at) as date) >= :start)
             and (cast(:end as date) is null or cast(coalesce(s.invoiced_at, s.ordered_at) as date) <= :end)
             and (cast(:ch as text) is null or s.channel = :ch)
             and (cast(:st as text) is null or s.status = :st)
             and (cast(:ds as text) is null or s.delivery_status = :ds)
             and (cast(:cid as bigint) is null or s.customer_id = :cid)
             and (cast(:q as text) is null or s.number ilike :q or c.name ilike :q or c.trade_name ilike :q)
           order by s.id desc
           limit :lim""",
        start=start, end=end, ch=channel, st=status, ds=delivery_status, cid=customer_id,
        q=f"%{search}%" if search else None, lim=limit,
    )


def sold_batches(uow: UnitOfWork, sale_id: int) -> list[dict]:
    """Net quantity sold per item and batch (sales minus reversals)."""
    return uow.all(
        """select m.sale_item_id, m.batch_id, b.code as batch_code, b.expires_on, b.status as batch_status,
                  p.name as product, p.unit,
                  -sum(m.quantity) as quantity,
                  max(m.unit_cost) as unit_cost
           from stock_movement m
           join sale_item si on si.id = m.sale_item_id
           join batch b on b.id = m.batch_id
           join product p on p.id = m.product_id
           where si.sale_id = :id and m.type in ('sale', 'reversal')
           group by m.sale_item_id, m.batch_id, b.code, b.expires_on, b.status, p.name, p.unit
           having -sum(m.quantity) > 0
           order by m.sale_item_id, b.expires_on""",
        id=sale_id,
    )


def returned_quantities(uow: UnitOfWork, sale_id: int) -> dict[tuple[int, int], Decimal]:
    rows = uow.all(
        """select sri.sale_item_id, sri.batch_id, sum(sri.quantity) as quantity
           from sale_return_item sri join sale_return sr on sr.id = sri.sale_return_id
           where sr.sale_id = :id group by sri.sale_item_id, sri.batch_id""",
        id=sale_id,
    )
    return {(r["sale_item_id"], r["batch_id"]): r["quantity"] for r in rows}


def receivables(uow: UnitOfWork, sale_id: int, today: date) -> list[dict]:
    return uow.all(
        """select ar.*, ar.amount - ar.deducted_amount as net_amount,
                  case when ar.status = 'open' and ar.due_date < :today then 'overdue'
                       else ar.status end as situation,
                  fa.name as financial_account
           from account_receivable ar
           left join financial_account fa on fa.id = ar.financial_account_id
           where ar.sale_id = :id order by ar.installment""",
        id=sale_id, today=today,
    )


def open_receivables_for_deduction(uow: UnitOfWork, sale_id: int) -> list[dict]:
    """Open titles of the sale, farthest due date first, locked."""
    return uow.all(
        """select * from account_receivable
           where sale_id = :id and status = 'open'
           order by due_date desc, id desc for update""",
        id=sale_id,
    )


def returns_of_sale(uow: UnitOfWork, sale_id: int) -> list[dict]:
    return uow.all(
        """select sr.*, u.name as created_by_name,
                  (select string_agg(p.name || ' ' || sri.quantity::text || ' (' || b.code || ', ' ||
                                     case sri.destination when 'restock' then 'estoque' else 'descarte' end || ')',
                                     '; ')
                     from sale_return_item sri
                     join sale_item si on si.id = sri.sale_item_id
                     join product p on p.id = si.product_id
                     join batch b on b.id = sri.batch_id
                    where sri.sale_return_id = sr.id) as items_summary
           from sale_return sr left join app_user u on u.id = sr.created_by
           where sr.sale_id = :id order by sr.id""",
        id=sale_id,
    )


def list_returns(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """select sr.id, sr.number, sr.returned_at, sr.reason, sr.refund_method, sr.total_amount,
                  s.number as sale_number, c.name as customer
           from sale_return sr
           join sale s on s.id = sr.sale_id
           join customer c on c.id = s.customer_id
           where cast(sr.returned_at as date) between :start and :end
           order by sr.id desc""",
        start=start, end=end,
    )


def pos_catalog(uow: UnitOfWork, today: date) -> list[dict]:
    """Finished goods with sellable balance (active, not expired batches) and next expiry."""
    return uow.all(
        """with b as (
               select bt.product_id, bt.id, bt.expires_on, coalesce(sum(m.quantity), 0) as balance
               from batch bt left join stock_movement m on m.batch_id = bt.id
               where bt.status = 'active' and bt.expires_on >= :today
               group by bt.product_id, bt.id, bt.expires_on
               having coalesce(sum(m.quantity), 0) > 0)
           select p.id, p.code, p.name, p.unit, p.wholesale_price, p.retail_price, p.unit_weight_kg,
                  coalesce(sum(b.balance), 0) as available, min(b.expires_on) as next_expiry
           from product p left join b on b.product_id = p.id
           where p.active and p.category = 'finished_good'
           group by p.id
           order by p.name""",
        today=today,
    )


def customer_sales(uow: UnitOfWork, customer_id: int, limit: int = 20) -> list[dict]:
    return uow.all(
        """select id, number, channel, status, delivery_status, total, invoiced_at, ordered_at
           from sale where customer_id = :id order by id desc limit :lim""",
        id=customer_id, lim=limit,
    )


def returned_vs_sold(uow: UnitOfWork, sale_id: int) -> tuple[Decimal, Decimal]:
    row = uow.one(
        """select coalesce((select sum(quantity) from sale_item where sale_id = :id), 0) as sold,
                  coalesce((select sum(sri.quantity) from sale_return_item sri
                              join sale_return sr on sr.id = sri.sale_return_id where sr.sale_id = :id), 0)
                  as returned""",
        id=sale_id,
    )
    return row["sold"], row["returned"]
