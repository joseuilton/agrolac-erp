"""SQL for the home dashboard (PNL-01) and the analytics preview."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def milk_on(uow: UnitOfWork, day: date) -> dict:
    return uow.one(
        """select
             coalesce(sum(liters) filter (where status = 'approved'), 0) as approved_liters,
             coalesce(sum(liters) filter (where status = 'approved' and source = 'own'), 0) as own_liters,
             coalesce(sum(liters) filter (where status = 'approved' and source <> 'own'), 0) as third_party_liters,
             coalesce(sum(liters) filter (where status = 'rejected'), 0) as rejected_liters,
             count(*) filter (where status <> 'canceled') as receipts
           from milk_receipt where reference_date = :d and status <> 'canceled'""",
        d=day,
    )


def raw_milk_balance(uow: UnitOfWork) -> dict:
    return uow.one(
        """select coalesce(sum(m.quantity), 0) as balance
           from stock_movement m join product p on p.id = m.product_id
           where p.category = 'raw_material'"""
    )


def production_on(uow: UnitOfWork, day: date) -> dict:
    head = uow.one(
        """select count(*) filter (where status = 'in_progress') as in_progress,
                  count(*) filter (where status = 'planned') as planned,
                  count(*) filter (where status = 'completed'
                                   and cast(completed_at at time zone 'America/Recife' as date) = :d) as completed_today
           from production_order""",
        d=day,
    )
    head["by_product"] = uow.all(
        """select p.name as product, p.unit, sum(po.produced_qty) as qty
           from production_order po join product p on p.id = po.product_id
           where po.status = 'completed'
             and cast(po.completed_at at time zone 'America/Recife' as date) = :d
           group by p.name, p.unit order by qty desc""",
        d=day,
    )
    head["kg_today"] = sum((r["qty"] for r in head["by_product"] if r["unit"] == "kg"), 0)
    return head


def sales_on(uow: UnitOfWork, day: date) -> dict:
    return uow.one(
        """select
             coalesce(sum(total) filter (where cast(invoiced_at at time zone 'America/Recife' as date) = :d), 0) as total,
             coalesce(sum(total) filter (where cast(invoiced_at at time zone 'America/Recife' as date) = :d
                                         and channel = 'counter'), 0) as counter_total,
             coalesce(sum(total) filter (where cast(invoiced_at at time zone 'America/Recife' as date) = :d
                                         and channel = 'wholesale'), 0) as wholesale_total,
             count(*) filter (where cast(invoiced_at at time zone 'America/Recife' as date) = :d) as count,
             coalesce(sum(total) filter (where cast(invoiced_at at time zone 'America/Recife' as date)
                                         = cast(:d as date) - 1), 0) as yesterday_total
           from sale where status = 'invoiced'""",
        d=day,
    ) | {
        "orders_to_invoice": uow.scalar("select count(*) from sale where status = 'order'"),
    }


def logistics(uow: UnitOfWork) -> dict:
    return uow.one(
        """select
             (select count(*) from trip where status = 'in_transit') as trips_in_transit,
             (select count(*) from trip where status = 'planned') as trips_planned,
             (select count(*) from sale where status = 'invoiced' and delivery_status = 'pending') as pending_deliveries,
             (select count(*) from sale where status = 'invoiced' and delivery_status = 'in_transit') as deliveries_in_transit"""
    )


def finance_on(uow: UnitOfWork, day: date) -> dict:
    return uow.one(
        """select
             (select coalesce(sum(amount - deducted_amount), 0) from account_receivable
               where status = 'open' and due_date = :d) as receivable_today,
             (select coalesce(sum(amount), 0) from account_payable
               where status = 'open' and due_date = :d) as payable_today,
             (select count(*) from account_receivable where status = 'open' and due_date < :d) as overdue_receivable_count,
             (select coalesce(sum(amount - deducted_amount), 0) from account_receivable
               where status = 'open' and due_date < :d) as overdue_receivable_amount,
             (select count(*) from account_payable where status = 'open' and due_date < :d) as overdue_payable_count,
             (select coalesce(sum(amount), 0) from account_payable
               where status = 'open' and due_date < :d) as overdue_payable_amount,
             (select coalesce(sum(balance), 0) from v_financial_account_balance
               where active and type = 'cash') as cash_balance,
             (select coalesce(sum(balance), 0) from v_financial_account_balance
               where active) as total_balance""",
        d=day,
    )


def alerts(uow: UnitOfWork, today: date, expiry_days: int, tolerance_days: int) -> dict:
    return uow.one(
        """select
             (select count(*) from v_batch_stock where balance > 0
                and (status = 'expired' or (status = 'active' and expires_on < :today))) as expired_batches,
             (select count(*) from v_batch_stock where status = 'active' and balance > 0
                and expires_on between :today and cast(:today as date) + :ed) as expiring_batches,
             (select count(*) from v_product_stock where active and min_stock > 0 and below_min) as below_min,
             (select count(distinct customer_id) from account_receivable
               where status = 'open' and due_date < cast(:today as date) - :tol) as blocked_customers""",
        today=today,
        ed=expiry_days,
        tol=tolerance_days,
    ) | {
        "below_min_items": uow.all(
            """select name, unit, balance, min_stock from v_product_stock
               where active and min_stock > 0 and below_min order by name limit 5"""),
    }


def last_days_series(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """with days as (select cast(generate_series(cast(:s as date), cast(:e as date), interval '1 day') as date) as d)
           select d.d as day,
                  coalesce((select sum(liters) from milk_receipt
                            where status = 'approved' and reference_date = d.d), 0) as liters,
                  coalesce((select sum(po.produced_qty) from production_order po join product p on p.id = po.product_id
                            where po.status = 'completed' and p.unit = 'kg'
                              and cast(po.completed_at at time zone 'America/Recife' as date) = d.d), 0) as kg
           from days d order by d.d""",
        s=start,
        e=end,
    )


# ------------------------------------------------------------------ analytics preview (2nd evaluation)
def monthly_revenue_by_channel(uow: UnitOfWork, today: date, months: int) -> list[dict]:
    return uow.all(
        """select cast(date_trunc('month', sale_date) as date) as month, channel,
                  sum(revenue) as revenue, sum(margin) as margin
           from v_sales_items
           where sale_date >= cast(date_trunc('month', cast(:today as date)) as date) - make_interval(months => :m)
           group by 1, 2 order by 1, 2""",
        m=months,
        today=today,
    )


def margin_by_product(uow: UnitOfWork, today: date, months: int) -> list[dict]:
    return uow.all(
        """select product, sum(revenue) as revenue, sum(cost) as cost, sum(margin) as margin,
                  case when sum(revenue) > 0 then sum(margin) / sum(revenue) * 100 end as margin_pct
           from v_sales_items
           where sale_date >= cast(:today as date) - make_interval(months => :m)
           group by product order by revenue desc""",
        m=months,
        today=today,
    )


def milk_by_source_month(uow: UnitOfWork, today: date, months: int) -> list[dict]:
    return uow.all(
        """select cast(date_trunc('month', reference_date) as date) as month, source,
                  sum(approved_liters) as approved_liters, sum(rejected_liters) as rejected_liters,
                  sum(amount) as amount,
                  case when sum(approved_liters) > 0 then sum(amount) / sum(approved_liters) end as avg_price
           from v_milk_received
           where reference_date >= cast(date_trunc('month', cast(:today as date)) as date) - make_interval(months => :m)
           group by 1, 2 order by 1, 2""",
        m=months,
        today=today,
    )


def yield_by_product(uow: UnitOfWork, today: date, months: int) -> list[dict]:
    return uow.all(
        """select product, unit, count(*) as orders,
                  avg(expected_yield_ratio) as expected_ratio,
                  sum(raw_material_qty) / nullif(sum(produced_qty), 0) as actual_ratio,
                  avg(deviation_pct) as avg_deviation_pct,
                  sum(total_cost) / nullif(sum(produced_qty), 0) as avg_unit_cost
           from v_production
           where status = 'completed' and completed_on >= cast(:today as date) - make_interval(months => :m)
           group by product, unit order by product""",
        m=months,
        today=today,
    )


def overdue_by_customer(uow: UnitOfWork, today: date, limit: int = 10) -> list[dict]:
    return uow.all(
        """select customer, customer_city as city, count(*) as titles, sum(net_amount) as amount,
                  max(days_overdue) as max_days
           from (select customer, customer_city, net_amount,
                        cast(:today as date) - due_date as days_overdue
                 from v_accounts_receivable where status = 'open' and due_date < :today) t
           group by customer, customer_city order by amount desc limit :l""",
        l=limit,
        today=today,
    )
