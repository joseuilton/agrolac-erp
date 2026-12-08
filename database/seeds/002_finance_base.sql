-- AgroLac ERP — financial categories, financial accounts and the "Consumidor final" customer
-- Category/account/customer names are shown in the UI, so they stay in Portuguese.

insert into financial_category (code, name, type, group_name) values
('SALES',            'Venda de produtos',      'income',  'sales'),
('OTHER_INCOME',     'Outras receitas',        'income',  'other'),
('MILK_PRODUCER',    'Leite de produtores',    'expense', 'raw_material'),
('MILK_SUPPLIER',    'Leite de fornecedores',  'expense', 'raw_material'),
('PRODUCTION_INPUTS','Insumos de produção',    'expense', 'inputs'),
('HERD_INPUTS',      'Insumos do rebanho',     'expense', 'herd'),
('SERVICES',         'Serviços de terceiros',  'expense', 'administrative'),
('FREIGHT',          'Combustível e fretes',   'expense', 'logistics'),
('SALES_RETURNS',    'Devoluções de vendas',   'expense', 'sales'),
('PAYROLL',          'Salários',               'expense', 'payroll'),
('ENERGY',           'Energia elétrica',       'expense', 'administrative'),
('WATER',            'Água',                   'expense', 'administrative'),
('FIREWOOD',         'Lenha',                  'expense', 'inputs'),
('MAINTENANCE',      'Manutenção',             'expense', 'administrative'),
('TAXES',            'Impostos',               'expense', 'taxes'),
('OTHER_EXPENSES',   'Outras despesas',        'expense', 'other')
on conflict (name) do nothing;

insert into financial_account (name, type, opening_balance, opening_balance_date, allow_negative_balance) values
('Caixa da loja',   'cash', 500.00,   current_date - 180, false),
('Banco do Brasil', 'bank', 15000.00, current_date - 180, true)
on conflict (name) do nothing;

-- Customer id 1 = walk-in customer for counter sales. Cannot be edited/removed.
insert into customer (id, type, name, city, state, credit_limit, payment_term_days)
overriding system value
values (1, 'retail', 'Consumidor final', 'Venturosa', 'PE', 0, 0)
on conflict (id) do nothing;
select setval(pg_get_serial_sequence('customer', 'id'), greatest((select max(id) from customer), 1));
