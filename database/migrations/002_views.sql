-- =====================================================================
-- AgroLac ERP — 002_views.sql
-- Support views for screens and base for BI (2nd evaluation)
-- =====================================================================

create or replace view v_product_stock as
select p.id                            as product_id,
       p.code,
       p.name,
       p.category,
       p.unit,
       p.tracks_batch,
       p.min_stock,
       p.average_cost,
       p.active,
       coalesce(sum(m.quantity), 0)    as balance,
       case when p.tracks_batch
            then coalesce(sum(m.quantity * coalesce(b.unit_cost, 0)), 0)
            else coalesce(sum(m.quantity), 0) * p.average_cost
       end                             as stock_value,
       coalesce(sum(m.quantity), 0) < p.min_stock as below_min
from product p
left join stock_movement m on m.product_id = p.id
left join batch b on b.id = m.batch_id
group by p.id;

create or replace view v_batch_stock as
select b.id                           as batch_id,
       b.code,
       b.product_id,
       p.name                         as product,
       p.unit,
       b.kind,
       b.manufactured_on,
       b.expires_on,
       (b.expires_on - current_date)  as days_to_expire,
       b.initial_qty,
       b.unit_cost,
       b.status,
       b.production_order_id,
       coalesce(sum(m.quantity), 0)   as balance
from batch b
join product p on p.id = b.product_id
left join stock_movement m on m.batch_id = b.id
group by b.id, p.name, p.unit;

create or replace view v_stock_ledger as
select m.id,
       m.moved_at,
       m.product_id,
       p.name as product,
       p.unit,
       m.batch_id,
       b.code as batch,
       m.type,
       m.quantity,
       m.unit_cost,
       m.total_value,
       m.balance_after,
       m.reason,
       coalesce(
         case when m.milk_receipt_id     is not null then 'Entrada de leite #' || m.milk_receipt_id end,
         case when m.purchase_item_id    is not null then 'Compra ' || pu.number end,
         case when m.production_order_id is not null then 'OP ' || po.code end,
         case when m.sale_item_id        is not null then 'Venda ' || s.number end,
         case when m.sale_return_item_id is not null then 'Devolução ' || sr.number end,
         case when m.reversed_movement_id is not null then 'Estorno do mov. #' || m.reversed_movement_id end,
         'Manual'
       ) as document,
       m.milk_receipt_id, m.purchase_item_id, m.production_order_id, m.sale_item_id, m.sale_return_item_id,
       m.reversed_movement_id,
       u.name as user_name
from stock_movement m
join product p on p.id = m.product_id
left join batch b on b.id = m.batch_id
left join purchase_item pi on pi.id = m.purchase_item_id
left join purchase pu on pu.id = pi.purchase_id
left join production_order po on po.id = m.production_order_id
left join sale_item si on si.id = m.sale_item_id
left join sale s on s.id = si.sale_id
left join sale_return_item sri on sri.id = m.sale_return_item_id
left join sale_return sr on sr.id = sri.sale_return_id
left join app_user u on u.id = m.user_id;

create or replace view v_accounts_payable as
select ap.*,
       ap.amount + ap.interest - ap.discount as net_amount,
       su.name  as supplier,
       fc.name  as category,
       fc.group_name as category_group,
       case when ap.status = 'open' and ap.due_date < current_date then 'overdue'
            else ap.status end as situation,
       case when ap.status = 'open' and ap.due_date < current_date
            then current_date - ap.due_date else 0 end as days_overdue
from account_payable ap
left join supplier su on su.id = ap.supplier_id
join financial_category fc on fc.id = ap.category_id;

create or replace view v_accounts_receivable as
select ar.*,
       ar.amount - ar.deducted_amount as net_amount,
       c.name  as customer,
       c.city  as customer_city,
       fc.name as category,
       s.number as sale_number,
       case when ar.status = 'open' and ar.due_date < current_date then 'overdue'
            else ar.status end as situation,
       case when ar.status = 'open' and ar.due_date < current_date
            then current_date - ar.due_date else 0 end as days_overdue
from account_receivable ar
join customer c on c.id = ar.customer_id
join financial_category fc on fc.id = ar.category_id
left join sale s on s.id = ar.sale_id;

create or replace view v_financial_account_balance as
select fa.id as financial_account_id,
       fa.name,
       fa.type,
       fa.active,
       fa.allow_negative_balance,
       fa.opening_balance
         + coalesce(sum(case when fe.type = 'inflow' then fe.amount else -fe.amount end), 0) as balance
from financial_account fa
left join financial_entry fe on fe.financial_account_id = fa.id
group by fa.id;

create or replace view v_daily_cash_flow as
select fe.entry_date,
       fe.financial_account_id,
       sum(case when fe.type = 'inflow'  then fe.amount else 0 end) as inflows,
       sum(case when fe.type = 'outflow' then fe.amount else 0 end) as outflows
from financial_entry fe
group by fe.entry_date, fe.financial_account_id;

create or replace view v_production as
select po.id, po.code, po.status,
       po.planned_date,
       (po.completed_at at time zone 'America/Recife')::date as completed_on,
       p.id as product_id, p.name as product, p.unit,
       rm.name as raw_material,
       po.raw_material_qty,
       po.expected_qty,
       po.produced_qty,
       po.by_product_qty,
       r.base_quantity / r.expected_yield as expected_yield_ratio,
       po.actual_yield,
       po.total_cost,
       po.unit_cost,
       case when po.produced_qty is not null and po.expected_qty > 0
            then round((po.produced_qty - po.expected_qty) / po.expected_qty * 100, 2)
       end as deviation_pct
from production_order po
join product p on p.id = po.product_id
join recipe r on r.id = po.recipe_id
join product rm on rm.id = r.raw_material_id;

create or replace view v_sales_items as
select s.id as sale_id, s.number, s.channel,
       (s.invoiced_at at time zone 'America/Recife')::date as sale_date,
       s.invoiced_at,
       c.id as customer_id, c.name as customer, c.city,
       p.id as product_id, p.name as product, p.unit,
       si.quantity,
       si.unit_price,
       si.subtotal as revenue,
       coalesce(si.unit_cost, 0) * si.quantity as cost,
       si.subtotal - coalesce(si.unit_cost, 0) * si.quantity as margin
from sale s
join sale_item si on si.sale_id = s.id
join customer c on c.id = s.customer_id
join product p on p.id = si.product_id
where s.status = 'invoiced';

create or replace view v_milk_received as
select mr.reference_date,
       mr.source,
       mr.supplier_id,
       coalesce(su.name, 'Rebanho próprio') as supplier,
       sum(case when mr.status = 'approved' then mr.liters else 0 end) as approved_liters,
       sum(case when mr.status = 'rejected' then mr.liters else 0 end) as rejected_liters,
       sum(case when mr.status = 'approved' then mr.total_amount else 0 end) as amount,
       case when sum(case when mr.status = 'approved' then mr.liters else 0 end) > 0
            then sum(case when mr.status = 'approved' then mr.total_amount else 0 end)
                 / sum(case when mr.status = 'approved' then mr.liters else 0 end)
       end as avg_price_per_liter
from milk_receipt mr
left join supplier su on su.id = mr.supplier_id
where mr.status <> 'canceled'
group by mr.reference_date, mr.source, mr.supplier_id, su.name;
