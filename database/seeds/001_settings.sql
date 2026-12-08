-- AgroLac ERP — business-rule settings
insert into setting (key, value, value_type, group_name, description) values
('milk.acidity_min',               '14',   'number', 'Leite',      'Acidez mínima aceita na recepção (°Dornic)'),
('milk.acidity_max',               '18',   'number', 'Leite',      'Acidez máxima aceita na recepção (°Dornic)'),
('milk.temperature_max',           '7',    'number', 'Leite',      'Temperatura máxima do leite de terceiros na recepção (°C)'),
('milk.fat_bonus_min',             '3.5',  'number', 'Leite',      'Gordura média mínima (%) para o produtor ganhar bonificação no fechamento'),
('milk.bonus_per_liter',           '0.05', 'number', 'Leite',      'Bonificação por litro (R$) quando a gordura média atinge o mínimo'),
('milk.own_reference_cost',        '1.80', 'number', 'Leite',      'Custo de referência do litro de leite do rebanho próprio (R$)'),
('milking.max_liters_per_animal',  '40',   'number', 'Ordenha',    'Máximo de litros por animal em um turno'),
('production.max_yield_deviation_pct', '15', 'number', 'Produção', 'Desvio de rendimento (%) acima do qual a justificativa é obrigatória'),
('sales.max_discount_sales_pct',   '5',    'number', 'Vendas',     'Desconto máximo (%) permitido ao perfil Vendas'),
('sales.max_discount_manager_pct', '15',   'number', 'Vendas',     'Desconto máximo (%) permitido a Gerente/Admin'),
('finance.overdue_tolerance_days', '5',    'number', 'Financeiro', 'Dias de atraso tolerados antes de bloquear vendas a prazo do cliente'),
('operation.max_backdate_days',    '30',   'number', 'Operação',   'Quantos dias para trás uma operação pode ser lançada (admin é isento)'),
('stock.expiry_alert_days',        '5',    'number', 'Estoque',    'Antecedência (dias) do alerta de vencimento de lotes'),
('purchase.installment_interval_days', '30', 'number', 'Compras',  'Intervalo (dias) entre parcelas de compras a prazo'),
('company.name',                   'Laticínio Venturosa', 'text', 'Empresa', 'Nome exibido no sistema e nos comprovantes'),
('company.city',                   'Venturosa/PE',        'text', 'Empresa', 'Cidade exibida no sistema e nos comprovantes'),
('company.document',               '',                    'text', 'Empresa', 'CNPJ exibido nos comprovantes (opcional)')
on conflict (key) do nothing;
