"""Page registry: sections, titles (pt-BR), icons and which roles can see each page.

``admin`` always sees everything. Services re-check permissions (defense in depth).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PAGES_DIR = Path(__file__).parent / "pages"

M, P, S, F = "manager", "production", "sales", "finance"
ALL = (M, P, S, F)


@dataclass(frozen=True)
class PageDef:
    section: str
    file: str
    title: str
    icon: str
    roles: tuple[str, ...]
    url: str
    default: bool = False


PAGES: list[PageDef] = [
    PageDef("", "home.py", "Início", ":material/dashboard:", ALL, "inicio", default=True),
    # Herd
    PageDef("Rebanho", "herd_animals.py", "Animais", ":material/pets:", (M, P), "animais"),
    PageDef("Rebanho", "herd_milking.py", "Ordenha", ":material/water_drop:", (M, P), "ordenha"),
    # Purchasing
    PageDef("Compras", "purchasing_milk_receipts.py", "Recepção de leite", ":material/local_drink:", (M, P, F), "recepcao-leite"),
    PageDef("Compras", "purchasing_inputs.py", "Compras de insumos", ":material/shopping_cart:", (M, P, F), "compras"),
    PageDef("Compras", "purchasing_settlements.py", "Fechamento de produtores", ":material/request_quote:", (M, F), "fechamentos"),
    # Production
    PageDef("Produção", "production_orders.py", "Ordens de produção", ":material/factory:", (M, P), "ordens-producao"),
    PageDef("Produção", "production_batches.py", "Lotes e rastreabilidade", ":material/qr_code_2:", (M, P, S), "lotes"),
    PageDef("Produção", "production_recipes.py", "Fichas técnicas", ":material/menu_book:", (M, P), "fichas-tecnicas"),
    # Inventory
    PageDef("Estoque", "inventory_balances.py", "Saldos", ":material/inventory_2:", ALL, "estoque"),
    PageDef("Estoque", "inventory_ledger.py", "Movimentações", ":material/swap_vert:", ALL, "movimentacoes"),
    PageDef("Estoque", "inventory_adjustments.py", "Ajustes e descartes", ":material/tune:", (M, P), "ajustes"),
    # Sales
    PageDef("Vendas", "sales_pos.py", "Balcão (PDV)", ":material/point_of_sale:", (M, S), "pdv"),
    PageDef("Vendas", "sales_orders.py", "Pedidos de atacado", ":material/receipt_long:", (M, S, F), "pedidos"),
    PageDef("Vendas", "sales_returns.py", "Devoluções", ":material/assignment_return:", (M, S), "devolucoes"),
    # Logistics
    PageDef("Logística", "logistics_trips.py", "Viagens", ":material/local_shipping:", (M, P, S), "viagens"),
    # Finance
    PageDef("Financeiro", "finance_payables.py", "Contas a pagar", ":material/call_made:", (M, F), "contas-pagar"),
    PageDef("Financeiro", "finance_receivables.py", "Contas a receber", ":material/call_received:", (M, F), "contas-receber"),
    PageDef("Financeiro", "finance_cash_flow.py", "Fluxo de caixa", ":material/account_balance_wallet:", (M, F), "fluxo-caixa"),
    # Master data
    PageDef("Cadastros", "master_customers.py", "Clientes", ":material/storefront:", (M, S), "clientes"),
    PageDef("Cadastros", "master_suppliers.py", "Fornecedores e produtores", ":material/agriculture:", (M, P, F), "fornecedores"),
    PageDef("Cadastros", "master_products.py", "Produtos", ":material/category:", (M, P), "produtos"),
    PageDef("Cadastros", "master_fleet_routes.py", "Frota e rotas", ":material/route:", (M,), "frota-rotas"),
    PageDef("Cadastros", "master_finance_plan.py", "Plano financeiro", ":material/account_tree:", (M, F), "plano-financeiro"),
    # Analytics (2nd evaluation)
    PageDef("Análises", "analytics.py", "Painel gerencial (2ª VA)", ":material/insights:", (M,), "analises"),
    # Admin
    PageDef("Administração", "admin_users.py", "Usuários", ":material/group:", (), "usuarios"),
    PageDef("Administração", "admin_settings.py", "Parâmetros", ":material/settings:", (), "parametros"),
    PageDef("Administração", "admin_audit.py", "Auditoria", ":material/history:", (M,), "auditoria"),
]


def pages_for(role: str) -> list[PageDef]:
    return [p for p in PAGES if role == "admin" or role in p.roles]


def can_access(role: str, file: str) -> bool:
    return any(p.file == file for p in pages_for(role))
