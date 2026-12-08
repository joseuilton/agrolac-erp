-- AgroLac ERP — products and recipes (illustrative values)
-- Product names are shown in the UI, so they stay in Portuguese.

insert into product (code, name, category, unit, shelf_life_days, wholesale_price, retail_price, unit_weight_kg, min_stock) values
-- raw material / by-product
('LC-001', 'Leite cru',                          'raw_material',     'L',  null, null,  null,  1.03, 0),
('SR-001', 'Soro de leite',                      'by_product',       'L',  1,    null,  null,  1.00, 0),
-- finished goods
('QC-001', 'Queijo coalho',                      'finished_good',    'kg', 30,   38.00, 45.00, 1.00, 20),
('QM-001', 'Queijo de manteiga',                 'finished_good',    'kg', 60,   44.00, 52.00, 1.00, 10),
('MT-001', 'Manteiga da terra (garrafa 500 ml)', 'finished_good',    'un', 180,  20.00, 25.00, 0.50, 10),
('RC-001', 'Ricota',                             'finished_good',    'kg', 10,   18.00, 24.00, 1.00, 5),
('DL-001', 'Doce de leite (pote 400 g)',         'finished_good',    'un', 120,  10.00, 15.00, 0.40, 20),
('IO-001', 'Iogurte (garrafa 1 L)',              'finished_good',    'un', 30,   8.00,  11.00, 1.05, 20),
('BL-001', 'Bebida láctea (garrafa 1 L)',        'finished_good',    'un', 30,   5.00,  7.00,  1.05, 20),
-- production inputs
('IN-COA', 'Coalho líquido',                     'production_input', 'L',  null, null, null, 1, 1),
('IN-CLO', 'Cloreto de cálcio',                  'production_input', 'L',  null, null, null, 1, 1),
('IN-SAL', 'Sal',                                'production_input', 'kg', null, null, null, 1, 10),
('IN-ACU', 'Açúcar',                             'production_input', 'kg', null, null, null, 1, 50),
('IN-FER', 'Fermento lácteo',                    'production_input', 'kg', null, null, null, 1, 0.5),
('IN-POL', 'Polpa de fruta',                     'production_input', 'kg', null, null, null, 1, 10),
('IN-EMB', 'Embalagem a vácuo',                  'production_input', 'un', null, null, null, 0.01, 200),
('IN-POT', 'Pote 400 g',                         'production_input', 'un', null, null, null, 0.02, 200),
('IN-G1L', 'Garrafa 1 L',                        'production_input', 'un', null, null, null, 0.05, 200),
('IN-G05', 'Garrafa 500 ml',                     'production_input', 'un', null, null, null, 0.03, 100),
-- herd inputs
('RB-RAC', 'Ração para gado leiteiro',           'herd_input',       'kg', null, null, null, 1, 500),
('RB-SMI', 'Sal mineral',                        'herd_input',       'kg', null, null, null, 1, 50),
('RB-MED', 'Medicamento veterinário (dose)',     'herd_input',       'un', null, null, null, 0.05, 10)
on conflict (code) do nothing;

-- Recipe header: quantities expressed per base_quantity of raw material (100 L)
insert into recipe (product_id, version, raw_material_id, base_quantity, expected_yield, by_product_id, expected_by_product, notes)
select p.id, 1, rm.id, 100, x.yield, bp.id, x.by_qty, x.notes
from (values
  ('QC-001', 'LC-001', 10.0,  'SR-001', 85.0, 'Coagulação 40 min a 35 °C, corte, dessoragem, salga e prensagem.'),
  ('QM-001', 'LC-001', 8.0,   'SR-001', 70.0, 'Coalhada ácida cozida com manteiga da terra.'),
  ('MT-001', 'LC-001', 8.0,   null,     null, 'Nata batida e cozida até clarificar; envase em garrafa 500 ml.'),
  ('RC-001', 'SR-001', 4.0,   null,     null, 'Soro aquecido a 90 °C com acidificação; coleta da massa flutuante.'),
  ('DL-001', 'LC-001', 100.0, null,     null, 'Leite + açúcar em tacho até ponto; envase quente em pote 400 g.'),
  ('IO-001', 'LC-001', 105.0, null,     null, 'Fermentação 6 h a 42 °C, adição de polpa e açúcar.'),
  ('BL-001', 'SR-001', 120.0, null,     null, 'Soro + fermento + polpa e açúcar; envase em garrafa 1 L.')
) as x(prod, rm, yield, bp, by_qty, notes)
join product p  on p.code  = x.prod
join product rm on rm.code = x.rm
left join product bp on bp.code = x.bp
on conflict (product_id, version) do nothing;

insert into recipe_item (recipe_id, input_id, quantity)
select r.id, i.id, x.qty
from (values
  ('QC-001', 'IN-COA', 0.04), ('QC-001', 'IN-CLO', 0.04), ('QC-001', 'IN-SAL', 0.20), ('QC-001', 'IN-EMB', 20),
  ('QM-001', 'IN-SAL', 0.15), ('QM-001', 'IN-EMB', 16),
  ('MT-001', 'IN-SAL', 0.05), ('MT-001', 'IN-G05', 8),
  ('RC-001', 'IN-SAL', 0.05), ('RC-001', 'IN-EMB', 8),
  ('DL-001', 'IN-ACU', 18.0), ('DL-001', 'IN-POT', 100),
  ('IO-001', 'IN-ACU', 8.0),  ('IO-001', 'IN-FER', 0.10), ('IO-001', 'IN-POL', 5.0), ('IO-001', 'IN-G1L', 105),
  ('BL-001', 'IN-ACU', 10.0), ('BL-001', 'IN-FER', 0.10), ('BL-001', 'IN-POL', 8.0), ('BL-001', 'IN-G1L', 120)
) as x(prod, inp, qty)
join product p on p.code = x.prod
join recipe r on r.product_id = p.id and r.version = 1
join product i on i.code = x.inp
on conflict (recipe_id, input_id) do nothing;
