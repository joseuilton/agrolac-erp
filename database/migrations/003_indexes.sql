-- =====================================================================
-- AgroLac ERP — 003_indexes.sql
-- =====================================================================
create index if not exists ix_customer_route          on customer (route_id);
create index if not exists ix_supplier_route          on supplier (route_id);
create index if not exists ix_recipe_item_recipe      on recipe_item (recipe_id);
create index if not exists ix_audit_occurred          on audit_log (occurred_at desc);
create index if not exists ix_audit_entity            on audit_log (entity, entity_id);

create index if not exists ix_mov_product_date        on stock_movement (product_id, moved_at);
create index if not exists ix_mov_batch               on stock_movement (batch_id);
create index if not exists ix_mov_milk_receipt        on stock_movement (milk_receipt_id);
create index if not exists ix_mov_purchase_item       on stock_movement (purchase_item_id);
create index if not exists ix_mov_production_order    on stock_movement (production_order_id);
create index if not exists ix_mov_sale_item           on stock_movement (sale_item_id);
create index if not exists ix_mov_reversed            on stock_movement (reversed_movement_id);

create index if not exists ix_batch_fefo              on batch (product_id, status, expires_on);
create index if not exists ix_batch_po                on batch (production_order_id);

create index if not exists ix_milk_date_source        on milk_receipt (reference_date, source);
create index if not exists ix_milk_supplier_date      on milk_receipt (supplier_id, reference_date);
create index if not exists ix_milk_trip               on milk_receipt (trip_id);
create index if not exists ix_milking_animal_date     on milking (animal_id, milking_date);
create index if not exists ix_milking_receipt         on milking (milk_receipt_id);

create index if not exists ix_purchase_supplier       on purchase (supplier_id, order_date);
create index if not exists ix_purchase_item_purchase  on purchase_item (purchase_id);
create index if not exists ix_po_status               on production_order (status, planned_date);
create index if not exists ix_consumption_po          on production_consumption (production_order_id);

create index if not exists ix_sale_invoiced_channel   on sale (invoiced_at, channel);
create index if not exists ix_sale_customer_status    on sale (customer_id, status);
create index if not exists ix_sale_trip               on sale (trip_id);
create index if not exists ix_sale_item_sale          on sale_item (sale_id);
create index if not exists ix_sale_return_sale        on sale_return (sale_id);
create index if not exists ix_trip_date               on trip (trip_date, status);

create index if not exists ix_ap_status_due           on account_payable (status, due_date);
create index if not exists ix_ar_status_due           on account_receivable (status, due_date);
create index if not exists ix_ar_customer_status      on account_receivable (customer_id, status);
create index if not exists ix_ar_sale                 on account_receivable (sale_id);
create index if not exists ix_entry_account_date      on financial_entry (financial_account_id, entry_date);
