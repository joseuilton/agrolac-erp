-- =====================================================================
-- AgroLac ERP — 001_schema.sql
-- Full database structure (PostgreSQL / Supabase)
-- =====================================================================

set client_min_messages = warning;

-- ---------------------------------------------------------------------
-- Document numbering (PV-2026-000001, OP-2026-000001 ...)
-- ---------------------------------------------------------------------
create table if not exists document_sequence (
    prefix     text not null,
    year       int  not null,
    last_value int  not null default 0,
    primary key (prefix, year)
);

create or replace function next_document_number(p_prefix text)
returns text
language plpgsql
as $$
declare
    v_year int := extract(year from (now() at time zone 'America/Recife'))::int;
    v_num  int;
begin
    insert into document_sequence (prefix, year, last_value)
    values (p_prefix, v_year, 1)
    on conflict (prefix, year)
    do update set last_value = document_sequence.last_value + 1
    returning last_value into v_num;
    return p_prefix || '-' || v_year || '-' || lpad(v_num::text, 6, '0');
end;
$$;

-- =====================================================================
-- 1. SECURITY AND CONFIGURATION
-- =====================================================================
create table app_user (
    id             bigint generated always as identity primary key,
    email          text not null unique check (email = lower(email)),
    name           text not null,
    role           text not null check (role in ('admin','manager','production','sales','finance')),
    active         boolean not null default true,
    last_login_at  timestamptz,
    created_at     timestamptz not null default now(),
    created_by     bigint references app_user(id),
    updated_at     timestamptz,
    updated_by     bigint references app_user(id)
);

create table setting (
    key         text primary key,
    value       text not null,
    value_type  text not null check (value_type in ('number','text','boolean')),
    group_name  text not null,
    description text not null,
    updated_at  timestamptz,
    updated_by  bigint references app_user(id)
);

create table audit_log (
    id          bigint generated always as identity primary key,
    occurred_at timestamptz not null default now(),
    user_id     bigint references app_user(id),
    action      text not null,
    entity      text not null,
    entity_id   bigint,
    details     jsonb
);

-- =====================================================================
-- 2. MASTER DATA
-- =====================================================================
create table route (
    id          bigint generated always as identity primary key,
    name        text not null unique,
    type        text not null check (type in ('collection','delivery')),
    description text,
    active      boolean not null default true,
    created_at  timestamptz not null default now(),
    created_by  bigint references app_user(id),
    updated_at  timestamptz,
    updated_by  bigint references app_user(id)
);

create table customer (
    id                bigint generated always as identity primary key,
    type              text not null check (type in ('wholesale','retail')),
    name              text not null,
    trade_name        text,
    document          text unique,
    phone             text,
    email             text,
    address           text,
    district          text,
    city              text not null default 'Venturosa',
    state             char(2) not null default 'PE',
    route_id          bigint references route(id),
    credit_limit      numeric(14,2) not null default 0 check (credit_limit >= 0),
    payment_term_days int not null default 0 check (payment_term_days >= 0),
    active            boolean not null default true,
    created_at        timestamptz not null default now(),
    created_by        bigint references app_user(id),
    updated_at        timestamptz,
    updated_by        bigint references app_user(id)
);

create table supplier (
    id                    bigint generated always as identity primary key,
    type                  text not null check (type in ('milk_producer','milk_supplier','inputs','services')),
    name                  text not null,
    document              text unique,
    phone                 text,
    email                 text,
    address               text,
    city                  text not null default 'Venturosa',
    state                 char(2) not null default 'PE',
    pix_key               text,
    base_price_per_liter  numeric(10,4),
    route_id              bigint references route(id),
    payment_term_days     int not null default 0 check (payment_term_days >= 0),
    active                boolean not null default true,
    created_at            timestamptz not null default now(),
    created_by            bigint references app_user(id),
    updated_at            timestamptz,
    updated_by            bigint references app_user(id),
    constraint ck_supplier_producer_price
        check (type <> 'milk_producer' or base_price_per_liter > 0)
);

create table product (
    id              bigint generated always as identity primary key,
    code            text not null unique,
    name            text not null unique,
    category        text not null check (category in
                      ('raw_material','production_input','herd_input','finished_good','by_product')),
    unit            text not null check (unit in ('L','kg','un')),
    tracks_batch    boolean generated always as (category in ('finished_good','by_product')) stored,
    shelf_life_days int,
    wholesale_price numeric(14,2),
    retail_price    numeric(14,2),
    unit_weight_kg  numeric(10,3) not null default 1 check (unit_weight_kg > 0),
    average_cost    numeric(14,4) not null default 0 check (average_cost >= 0),
    min_stock       numeric(14,3) not null default 0 check (min_stock >= 0),
    active          boolean not null default true,
    created_at      timestamptz not null default now(),
    created_by      bigint references app_user(id),
    updated_at      timestamptz,
    updated_by      bigint references app_user(id),
    constraint ck_product_shelf_life
        check (category not in ('finished_good','by_product') or shelf_life_days > 0),
    constraint ck_product_prices
        check (category <> 'finished_good' or (wholesale_price > 0 and retail_price > 0))
);

create table recipe (
    id                  bigint generated always as identity primary key,
    product_id          bigint not null references product(id),
    version             int not null,
    raw_material_id     bigint not null references product(id),
    base_quantity       numeric(14,3) not null default 100 check (base_quantity > 0),
    expected_yield      numeric(14,3) not null check (expected_yield > 0),
    by_product_id       bigint references product(id),
    expected_by_product numeric(14,3) check (expected_by_product is null or expected_by_product >= 0),
    active              boolean not null default true,
    notes               text,
    created_at          timestamptz not null default now(),
    created_by          bigint references app_user(id),
    unique (product_id, version)
);
create unique index ux_recipe_active on recipe (product_id) where active;

create table recipe_item (
    id        bigint generated always as identity primary key,
    recipe_id bigint not null references recipe(id) on delete cascade,
    input_id  bigint not null references product(id),
    quantity  numeric(14,4) not null check (quantity > 0),
    unique (recipe_id, input_id)
);

create table animal (
    id                bigint generated always as identity primary key,
    tag               text not null unique,
    name              text,
    breed             text,
    birth_date        date,
    status            text not null default 'lactating'
                        check (status in ('lactating','dry','heifer','culled')),
    last_calving_date date,
    notes             text,
    active            boolean not null default true,
    created_at        timestamptz not null default now(),
    created_by        bigint references app_user(id),
    updated_at        timestamptz,
    updated_by        bigint references app_user(id)
);

create table vehicle (
    id               bigint generated always as identity primary key,
    plate            text not null unique,
    description      text not null,
    usage_type       text not null check (usage_type in ('collection','delivery','mixed')),
    capacity_liters  numeric(10,2) check (capacity_liters is null or capacity_liters > 0),
    capacity_kg      numeric(10,2) check (capacity_kg is null or capacity_kg > 0),
    active           boolean not null default true,
    created_at       timestamptz not null default now(),
    created_by       bigint references app_user(id),
    updated_at       timestamptz,
    updated_by       bigint references app_user(id),
    constraint ck_vehicle_capacity check (
        (usage_type = 'collection' and capacity_liters is not null) or
        (usage_type = 'delivery'   and capacity_kg is not null) or
        (usage_type = 'mixed'      and capacity_liters is not null and capacity_kg is not null))
);

create table driver (
    id             bigint generated always as identity primary key,
    name           text not null,
    tax_id         text not null unique,
    license_number text not null,
    phone          text,
    active         boolean not null default true,
    created_at     timestamptz not null default now(),
    created_by     bigint references app_user(id),
    updated_at     timestamptz,
    updated_by     bigint references app_user(id)
);

create table financial_category (
    id         bigint generated always as identity primary key,
    code       text unique,   -- system categories used by integrations (e.g. SALES)
    name       text not null unique,
    type       text not null check (type in ('income','expense')),
    group_name text not null check (group_name in ('sales','raw_material','inputs','herd','logistics',
                                                   'payroll','administrative','taxes','other')),
    active     boolean not null default true,
    created_at timestamptz not null default now(),
    created_by bigint references app_user(id),
    updated_at timestamptz,
    updated_by bigint references app_user(id)
);

create table financial_account (
    id                     bigint generated always as identity primary key,
    name                   text not null unique,
    type                   text not null check (type in ('cash','bank')),
    opening_balance        numeric(14,2) not null default 0,
    opening_balance_date   date not null default current_date,
    allow_negative_balance boolean not null default false,
    active                 boolean not null default true,
    created_at             timestamptz not null default now(),
    created_by             bigint references app_user(id),
    updated_at             timestamptz,
    updated_by             bigint references app_user(id)
);

-- =====================================================================
-- 3. LOGISTICS, PURCHASING AND HERD
-- =====================================================================
create table trip (
    id             bigint generated always as identity primary key,
    number         text not null unique,
    type           text not null check (type in ('collection','delivery')),
    trip_date      date not null,
    route_id       bigint not null references route(id),
    vehicle_id     bigint not null references vehicle(id),
    driver_id      bigint not null references driver(id),
    status         text not null default 'planned'
                     check (status in ('planned','in_transit','completed','canceled')),
    start_km       numeric(10,1) check (start_km is null or start_km >= 0),
    end_km         numeric(10,1),
    departed_at    timestamptz,
    returned_at    timestamptz,
    fuel_cost      numeric(14,2) not null default 0 check (fuel_cost >= 0),
    other_expenses numeric(14,2) not null default 0 check (other_expenses >= 0),
    notes          text,
    created_at     timestamptz not null default now(),
    created_by     bigint references app_user(id),
    canceled_at    timestamptz,
    canceled_by    bigint references app_user(id),
    cancel_reason  text,
    constraint ck_trip_km check (end_km is null or end_km >= start_km),
    constraint ck_trip_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table producer_settlement (
    id              bigint generated always as identity primary key,
    supplier_id     bigint not null references supplier(id),
    period_start    date not null,
    period_end      date not null,
    approved_liters numeric(14,2) not null default 0,
    rejected_liters numeric(14,2) not null default 0,
    avg_fat_pct     numeric(4,2),
    base_amount     numeric(14,2) not null default 0,
    bonus_amount    numeric(14,2) not null default 0,
    total_amount    numeric(14,2) not null default 0,
    due_date        date not null,
    status          text not null default 'confirmed' check (status in ('confirmed','canceled')),
    notes           text,
    created_at      timestamptz not null default now(),
    created_by      bigint references app_user(id),
    canceled_at     timestamptz,
    canceled_by     bigint references app_user(id),
    cancel_reason   text,
    constraint ck_settlement_period check (period_end >= period_start),
    constraint ck_settlement_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table milk_receipt (
    id               bigint generated always as identity primary key,
    received_at      timestamptz not null default now(),
    reference_date   date not null,
    shift            text check (shift in ('morning','afternoon')),
    source           text not null check (source in ('own','producer','supplier')),
    supplier_id      bigint references supplier(id),
    trip_id          bigint references trip(id),
    liters           numeric(10,2) not null check (liters > 0),
    temperature_c    numeric(4,1),
    acidity_dornic   numeric(4,1),
    fat_pct          numeric(4,2),
    antibiotic_test  text not null default 'not_tested'
                       check (antibiotic_test in ('negative','positive','not_tested')),
    status           text not null check (status in ('approved','rejected','canceled')),
    rejection_reason text,
    price_per_liter  numeric(10,4) not null default 0 check (price_per_liter >= 0),
    total_amount     numeric(14,2) not null default 0 check (total_amount >= 0),
    invoice_number   text,
    settlement_id    bigint references producer_settlement(id),
    created_at       timestamptz not null default now(),
    created_by       bigint references app_user(id),
    canceled_at      timestamptz,
    canceled_by      bigint references app_user(id),
    cancel_reason    text,
    constraint ck_milk_source check ((source = 'own') = (supplier_id is null)),
    constraint ck_milk_rejection check (status <> 'rejected' or rejection_reason is not null),
    constraint ck_milk_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table milking (
    id              bigint generated always as identity primary key,
    milking_date    date not null,
    shift           text not null check (shift in ('morning','afternoon')),
    animal_id       bigint not null references animal(id),
    liters          numeric(8,2) not null check (liters >= 0),
    milk_receipt_id bigint not null references milk_receipt(id),
    status          text not null default 'active' check (status in ('active','canceled')),
    created_at      timestamptz not null default now(),
    created_by      bigint references app_user(id)
);
create unique index ux_milking_animal_shift on milking (milking_date, shift, animal_id) where status = 'active';

create table purchase (
    id                   bigint generated always as identity primary key,
    number               text not null unique,
    supplier_id          bigint not null references supplier(id),
    order_date           date not null,
    expected_date        date,
    received_date        date,
    status               text not null default 'ordered' check (status in ('ordered','received','canceled')),
    invoice_number       text,
    payment_terms        text not null check (payment_terms in ('cash','installments')),
    installments         int not null default 1 check (installments between 1 and 12),
    financial_account_id bigint references financial_account(id),
    total_amount         numeric(14,2) not null default 0 check (total_amount >= 0),
    notes                text,
    created_at           timestamptz not null default now(),
    created_by           bigint references app_user(id),
    canceled_at          timestamptz,
    canceled_by          bigint references app_user(id),
    cancel_reason        text,
    constraint ck_purchase_cancel check (status <> 'canceled' or cancel_reason is not null),
    constraint ck_purchase_received check (received_date is null or received_date >= order_date)
);

create table purchase_item (
    id          bigint generated always as identity primary key,
    purchase_id bigint not null references purchase(id) on delete cascade,
    product_id  bigint not null references product(id),
    quantity    numeric(14,3) not null check (quantity > 0),
    unit_cost   numeric(14,4) not null check (unit_cost >= 0),
    subtotal    numeric(14,2) not null,
    unique (purchase_id, product_id)
);

-- =====================================================================
-- 4. PRODUCTION
-- =====================================================================
create table production_order (
    id               bigint generated always as identity primary key,
    code             text not null unique,
    recipe_id        bigint not null references recipe(id),
    product_id       bigint not null references product(id),
    planned_date     date not null,
    raw_material_qty numeric(14,3) not null check (raw_material_qty > 0),
    expected_qty     numeric(14,3) not null,
    produced_qty     numeric(14,3) check (produced_qty is null or produced_qty > 0),
    by_product_qty   numeric(14,3) check (by_product_qty is null or by_product_qty >= 0),
    actual_yield     numeric(10,4),
    total_cost       numeric(14,2),
    unit_cost        numeric(14,4),
    deviation_reason text,
    notes            text,
    status           text not null default 'planned'
                       check (status in ('planned','in_progress','completed','canceled')),
    started_at       timestamptz,
    completed_at     timestamptz,
    created_at       timestamptz not null default now(),
    created_by       bigint references app_user(id),
    canceled_at      timestamptz,
    canceled_by      bigint references app_user(id),
    cancel_reason    text,
    constraint ck_po_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table batch (
    id                  bigint generated always as identity primary key,
    code                text not null unique,
    product_id          bigint not null references product(id),
    production_order_id bigint not null references production_order(id),
    kind                text not null check (kind in ('main','by_product')),
    manufactured_on     date not null,
    expires_on          date not null,
    initial_qty         numeric(14,3) not null check (initial_qty > 0),
    unit_cost           numeric(14,4) not null default 0 check (unit_cost >= 0),
    status              text not null default 'active'
                          check (status in ('active','depleted','expired','discarded')),
    created_at          timestamptz not null default now(),
    created_by          bigint references app_user(id),
    constraint ck_batch_expiry check (expires_on >= manufactured_on)
);

create table production_consumption (
    id                  bigint generated always as identity primary key,
    production_order_id bigint not null references production_order(id),
    product_id          bigint not null references product(id),
    batch_id            bigint references batch(id),
    planned_qty         numeric(14,4) not null,
    consumed_qty        numeric(14,4) not null check (consumed_qty > 0),
    unit_cost           numeric(14,4) not null default 0,
    total_cost          numeric(14,2) not null default 0
);

-- =====================================================================
-- 5. SALES
-- =====================================================================
create table sale (
    id                   bigint generated always as identity primary key,
    number               text not null unique,
    channel              text not null check (channel in ('wholesale','counter')),
    customer_id          bigint not null references customer(id),
    ordered_at           timestamptz not null default now(),
    invoiced_at          timestamptz,
    status               text not null default 'order' check (status in ('order','invoiced','canceled')),
    delivery_status      text not null default 'pending'
                           check (delivery_status in ('not_applicable','pending','in_transit','delivered','returned')),
    payment_terms        text not null check (payment_terms in ('cash','installments')),
    payment_method       text not null check (payment_method in
                           ('cash','pix','debit_card','credit_card','bank_slip')),
    installments         int not null default 1 check (installments between 1 and 12),
    term_days            int not null default 0 check (term_days >= 0),
    subtotal             numeric(14,2) not null default 0,
    discount_amount      numeric(14,2) not null default 0 check (discount_amount >= 0),
    total                numeric(14,2) not null default 0 check (total >= 0),
    amount_received      numeric(14,2),
    change_amount        numeric(14,2),
    total_cost           numeric(14,2),
    financial_account_id bigint references financial_account(id),
    trip_id              bigint references trip(id),
    delivered_at         timestamptz,
    notes                text,
    created_at           timestamptz not null default now(),
    created_by           bigint references app_user(id),
    canceled_at          timestamptz,
    canceled_by          bigint references app_user(id),
    cancel_reason        text,
    constraint ck_sale_counter check (channel <> 'counter' or payment_terms = 'cash'),
    constraint ck_sale_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table sale_item (
    id           bigint generated always as identity primary key,
    sale_id      bigint not null references sale(id) on delete cascade,
    product_id   bigint not null references product(id),
    quantity     numeric(14,3) not null check (quantity > 0),
    unit_price   numeric(14,4) not null check (unit_price >= 0),
    discount_pct numeric(5,2) not null default 0 check (discount_pct between 0 and 100),
    subtotal     numeric(14,2) not null,
    unit_cost    numeric(14,4),
    unique (sale_id, product_id)
);

create table sale_return (
    id                   bigint generated always as identity primary key,
    number               text not null unique,
    sale_id              bigint not null references sale(id),
    returned_at          timestamptz not null default now(),
    reason               text not null check (reason in ('damaged','expired','customer_refusal','order_error','other')),
    refund_method        text not null check (refund_method in ('deduction','refund')),
    financial_account_id bigint references financial_account(id),
    total_amount         numeric(14,2) not null default 0,
    notes                text,
    created_at           timestamptz not null default now(),
    created_by           bigint references app_user(id)
);

create table sale_return_item (
    id             bigint generated always as identity primary key,
    sale_return_id bigint not null references sale_return(id) on delete cascade,
    sale_item_id   bigint not null references sale_item(id),
    batch_id       bigint not null references batch(id),
    quantity       numeric(14,3) not null check (quantity > 0),
    amount         numeric(14,2) not null,
    destination    text not null check (destination in ('restock','discard'))
);

-- =====================================================================
-- 6. INVENTORY (ledger)
-- =====================================================================
create table stock_movement (
    id                   bigint generated always as identity primary key,
    moved_at             timestamptz not null default now(),
    product_id           bigint not null references product(id),
    batch_id             bigint references batch(id),
    type                 text not null check (type in (
                           'milk_receipt','purchase_receipt','production_output','by_product_output',
                           'sale_return','adjustment_in',
                           'production_consumption','sale','discard','adjustment_out','internal_use',
                           'reversal')),
    quantity             numeric(14,3) not null check (quantity <> 0),
    unit_cost            numeric(14,4) not null default 0,
    total_value          numeric(14,2) not null default 0,
    balance_after        numeric(14,3) not null,
    milk_receipt_id      bigint references milk_receipt(id),
    purchase_item_id     bigint references purchase_item(id),
    production_order_id  bigint references production_order(id),
    sale_item_id         bigint references sale_item(id),
    sale_return_item_id  bigint references sale_return_item(id),
    reversed_movement_id bigint references stock_movement(id),
    reason               text,
    user_id              bigint references app_user(id),
    constraint ck_movement_sign check (
        (type in ('milk_receipt','purchase_receipt','production_output','by_product_output',
                  'sale_return','adjustment_in') and quantity > 0) or
        (type in ('production_consumption','sale','discard','adjustment_out','internal_use')
                  and quantity < 0) or
        (type = 'reversal' and reversed_movement_id is not null)),
    constraint ck_movement_balance check (balance_after >= 0)
);

-- =====================================================================
-- 7. FINANCE
-- =====================================================================
create table account_payable (
    id                   bigint generated always as identity primary key,
    description          text not null,
    supplier_id          bigint references supplier(id),
    category_id          bigint not null references financial_category(id),
    source               text not null check (source in
                           ('purchase','milk_receipt','producer_settlement','trip','manual')),
    purchase_id          bigint references purchase(id),
    milk_receipt_id      bigint references milk_receipt(id),
    settlement_id        bigint references producer_settlement(id),
    trip_id              bigint references trip(id),
    installment          int not null default 1,
    total_installments   int not null default 1,
    amount               numeric(14,2) not null check (amount > 0),
    issue_date           date not null default current_date,
    due_date             date not null,
    status               text not null default 'open' check (status in ('open','paid','canceled')),
    paid_on              date,
    interest             numeric(14,2) not null default 0 check (interest >= 0),
    discount             numeric(14,2) not null default 0 check (discount >= 0),
    amount_paid          numeric(14,2),
    financial_account_id bigint references financial_account(id),
    created_at           timestamptz not null default now(),
    created_by           bigint references app_user(id),
    canceled_at          timestamptz,
    canceled_by          bigint references app_user(id),
    cancel_reason        text,
    constraint ck_ap_due check (due_date >= issue_date),
    constraint ck_ap_source check (
        (source = 'purchase'            and purchase_id is not null) or
        (source = 'milk_receipt'        and milk_receipt_id is not null) or
        (source = 'producer_settlement' and settlement_id is not null) or
        (source = 'trip'                and trip_id is not null) or
        (source = 'manual')),
    constraint ck_ap_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table account_receivable (
    id                   bigint generated always as identity primary key,
    description          text not null,
    customer_id          bigint not null references customer(id),
    category_id          bigint not null references financial_category(id),
    source               text not null check (source in ('sale','manual')),
    sale_id              bigint references sale(id),
    installment          int not null default 1,
    total_installments   int not null default 1,
    amount               numeric(14,2) not null check (amount > 0),
    deducted_amount      numeric(14,2) not null default 0 check (deducted_amount >= 0),
    issue_date           date not null default current_date,
    due_date             date not null,
    status               text not null default 'open' check (status in ('open','received','canceled')),
    received_on          date,
    interest             numeric(14,2) not null default 0 check (interest >= 0),
    discount             numeric(14,2) not null default 0 check (discount >= 0),
    amount_received      numeric(14,2),
    financial_account_id bigint references financial_account(id),
    created_at           timestamptz not null default now(),
    created_by           bigint references app_user(id),
    canceled_at          timestamptz,
    canceled_by          bigint references app_user(id),
    cancel_reason        text,
    constraint ck_ar_deducted check (deducted_amount <= amount),
    constraint ck_ar_due check (due_date >= issue_date),
    constraint ck_ar_source check (source <> 'sale' or sale_id is not null),
    constraint ck_ar_cancel check (status <> 'canceled' or cancel_reason is not null)
);

create table financial_entry (
    id                    bigint generated always as identity primary key,
    entry_date            date not null,
    financial_account_id  bigint not null references financial_account(id),
    type                  text not null check (type in ('inflow','outflow')),
    amount                numeric(14,2) not null check (amount > 0),
    category_id           bigint references financial_category(id),
    source                text not null check (source in ('receipt','payment','refund','transfer','reversal')),
    account_payable_id    bigint references account_payable(id),
    account_receivable_id bigint references account_receivable(id),
    sale_return_id        bigint references sale_return(id),
    paired_entry_id       bigint references financial_entry(id),
    reversed_entry_id     bigint references financial_entry(id),
    description           text not null,
    user_id               bigint references app_user(id),
    created_at            timestamptz not null default now()
);
