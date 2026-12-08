"""UI labels (Portuguese) and badge tones for every domain value stored in English.

Usage:
    label("sale.status", "invoiced")      -> "Faturada"
    tone("sale.status", "invoiced")       -> "success"
    options("sale.payment_method")        -> ["cash", "pix", ...]  (for selectboxes,
                                              combine with format_func=labeler("sale.payment_method"))
Tones: neutral | info | warning | success | danger
"""

from __future__ import annotations

from typing import Callable

LABELS: dict[str, dict[str, tuple[str, str]]] = {
    "user.role": {
        "admin": ("Administrador", "danger"),
        "manager": ("Gerente", "info"),
        "production": ("Produção", "warning"),
        "sales": ("Vendas", "success"),
        "finance": ("Financeiro", "neutral"),
    },
    "setting.value_type": {
        "number": ("Número", "neutral"),
        "text": ("Texto", "neutral"),
        "boolean": ("Sim/Não", "neutral"),
    },
    "route.type": {
        "collection": ("Coleta", "info"),
        "delivery": ("Entrega", "success"),
    },
    "customer.type": {
        "wholesale": ("Atacado", "info"),
        "retail": ("Varejo", "neutral"),
    },
    "supplier.type": {
        "milk_producer": ("Produtor de leite", "success"),
        "milk_supplier": ("Fornecedor de leite", "info"),
        "inputs": ("Insumos", "warning"),
        "services": ("Serviços", "neutral"),
    },
    "product.category": {
        "raw_material": ("Matéria-prima", "info"),
        "production_input": ("Insumo de produção", "warning"),
        "herd_input": ("Insumo do rebanho", "neutral"),
        "finished_good": ("Produto acabado", "success"),
        "by_product": ("Subproduto", "neutral"),
    },
    "product.unit": {
        "L": ("Litro (L)", "neutral"),
        "kg": ("Quilo (kg)", "neutral"),
        "un": ("Unidade (un)", "neutral"),
    },
    "animal.status": {
        "lactating": ("Em lactação", "success"),
        "dry": ("Seca", "neutral"),
        "heifer": ("Novilha", "neutral"),
        "culled": ("Descartada", "danger"),
    },
    "vehicle.usage_type": {
        "collection": ("Coleta", "info"),
        "delivery": ("Entrega", "success"),
        "mixed": ("Misto", "neutral"),
    },
    "financial_category.type": {
        "income": ("Receita", "success"),
        "expense": ("Despesa", "danger"),
    },
    "financial_category.group_name": {
        "sales": ("Vendas", "neutral"),
        "raw_material": ("Matéria-prima", "neutral"),
        "inputs": ("Insumos", "neutral"),
        "herd": ("Rebanho", "neutral"),
        "logistics": ("Logística", "neutral"),
        "payroll": ("Pessoal", "neutral"),
        "administrative": ("Administrativo", "neutral"),
        "taxes": ("Impostos", "neutral"),
        "other": ("Outros", "neutral"),
    },
    "financial_account.type": {
        "cash": ("Caixa", "neutral"),
        "bank": ("Banco", "info"),
    },
    "shift": {
        "morning": ("Manhã", "neutral"),
        "afternoon": ("Tarde", "neutral"),
    },
    "milk_receipt.source": {
        "own": ("Próprio", "success"),
        "producer": ("Produtor", "info"),
        "supplier": ("Fornecedor", "neutral"),
    },
    "milk_receipt.status": {
        "approved": ("Aprovada", "success"),
        "rejected": ("Reprovada", "danger"),
        "canceled": ("Cancelada", "neutral"),
    },
    "milk_receipt.antibiotic_test": {
        "negative": ("Negativo", "success"),
        "positive": ("Positivo", "danger"),
        "not_tested": ("Não realizado", "warning"),
    },
    "milking.status": {
        "active": ("Ativa", "success"),
        "canceled": ("Cancelada", "neutral"),
    },
    "purchase.status": {
        "ordered": ("Pedido", "neutral"),
        "received": ("Recebida", "success"),
        "canceled": ("Cancelada", "danger"),
    },
    "payment_terms": {
        "cash": ("À vista", "neutral"),
        "installments": ("A prazo", "info"),
    },
    "producer_settlement.status": {
        "confirmed": ("Confirmado", "success"),
        "canceled": ("Cancelado", "danger"),
    },
    "production_order.status": {
        "planned": ("Planejada", "neutral"),
        "in_progress": ("Em produção", "info"),
        "completed": ("Concluída", "success"),
        "canceled": ("Cancelada", "danger"),
    },
    "batch.status": {
        "active": ("Ativo", "success"),
        "depleted": ("Esgotado", "neutral"),
        "expired": ("Vencido", "danger"),
        "discarded": ("Descartado", "danger"),
    },
    "batch.kind": {
        "main": ("Principal", "neutral"),
        "by_product": ("Subproduto", "neutral"),
    },
    "batch.expiry": {
        "ok": ("No prazo", "success"),
        "soon": ("Vence em breve", "warning"),
        "expired": ("Vencido", "danger"),
        "none": ("Sem saldo", "neutral"),
    },
    "stock.level": {
        "ok": ("Normal", "success"),
        "low": ("Abaixo do mínimo", "danger"),
        "empty": ("Sem estoque", "danger"),
        "none": ("Sem mínimo", "neutral"),
    },
    "stock_movement.type": {
        "milk_receipt": ("Entrada de leite", "success"),
        "purchase_receipt": ("Entrada de compra", "success"),
        "production_output": ("Produção", "success"),
        "by_product_output": ("Subproduto", "success"),
        "sale_return": ("Devolução de venda", "success"),
        "adjustment_in": ("Ajuste (+)", "info"),
        "production_consumption": ("Consumo na produção", "warning"),
        "sale": ("Venda", "warning"),
        "discard": ("Descarte", "danger"),
        "adjustment_out": ("Ajuste (−)", "info"),
        "internal_use": ("Consumo interno", "warning"),
        "reversal": ("Estorno", "neutral"),
    },
    "discard.reason": {
        "expired": ("Vencido", "danger"),
        "damaged": ("Avaria", "danger"),
        "quality": ("Qualidade", "warning"),
        "other": ("Outro", "neutral"),
    },
    "sale.channel": {
        "wholesale": ("Atacado", "info"),
        "counter": ("Balcão", "success"),
    },
    "sale.status": {
        "order": ("Pedido", "neutral"),
        "invoiced": ("Faturada", "success"),
        "canceled": ("Cancelada", "danger"),
    },
    "sale.delivery_status": {
        "not_applicable": ("Não se aplica", "neutral"),
        "pending": ("Aguardando", "warning"),
        "in_transit": ("Em rota", "info"),
        "delivered": ("Entregue", "success"),
        "returned": ("Devolvida", "danger"),
    },
    "sale.payment_method": {
        "cash": ("Dinheiro", "neutral"),
        "pix": ("Pix", "neutral"),
        "debit_card": ("Cartão de débito", "neutral"),
        "credit_card": ("Cartão de crédito", "neutral"),
        "bank_slip": ("Boleto", "neutral"),
    },
    "sale_return.reason": {
        "damaged": ("Avaria", "danger"),
        "expired": ("Vencido", "danger"),
        "customer_refusal": ("Recusa do cliente", "warning"),
        "order_error": ("Erro no pedido", "warning"),
        "other": ("Outro", "neutral"),
    },
    "sale_return.refund_method": {
        "deduction": ("Abater nos títulos", "neutral"),
        "refund": ("Reembolsar", "neutral"),
    },
    "sale_return_item.destination": {
        "restock": ("Volta ao estoque", "success"),
        "discard": ("Descarte", "danger"),
    },
    "trip.type": {
        "collection": ("Coleta", "info"),
        "delivery": ("Entrega", "success"),
    },
    "trip.status": {
        "planned": ("Planejada", "neutral"),
        "in_transit": ("Em rota", "info"),
        "completed": ("Concluída", "success"),
        "canceled": ("Cancelada", "danger"),
    },
    "account.situation": {
        "open": ("Aberta", "warning"),
        "overdue": ("Vencida", "danger"),
        "paid": ("Paga", "success"),
        "received": ("Recebida", "success"),
        "canceled": ("Cancelada", "neutral"),
    },
    "account_payable.source": {
        "purchase": ("Compra", "neutral"),
        "milk_receipt": ("Entrada de leite", "neutral"),
        "producer_settlement": ("Fechamento de produtor", "neutral"),
        "trip": ("Viagem", "neutral"),
        "manual": ("Manual", "neutral"),
    },
    "account_receivable.source": {
        "sale": ("Venda", "neutral"),
        "manual": ("Manual", "neutral"),
    },
    "financial_entry.type": {
        "inflow": ("Entrada", "success"),
        "outflow": ("Saída", "danger"),
    },
    "financial_entry.source": {
        "receipt": ("Recebimento", "success"),
        "payment": ("Pagamento", "danger"),
        "refund": ("Reembolso", "warning"),
        "transfer": ("Transferência", "info"),
        "reversal": ("Estorno", "neutral"),
    },
    "audit.action": {
        "create": ("Criação", "success"),
        "update": ("Alteração", "info"),
        "deactivate": ("Inativação", "warning"),
        "reactivate": ("Reativação", "info"),
        "delete": ("Exclusão", "danger"),
        "cancel": ("Cancelamento", "danger"),
        "reverse": ("Estorno", "warning"),
        "login": ("Login", "neutral"),
        "login_denied": ("Login negado", "danger"),
        "invoice": ("Faturamento", "success"),
        "deliver": ("Entrega", "success"),
        "start": ("Início", "info"),
        "complete": ("Conclusão", "success"),
    },
}


def label(domain: str, value: str | None) -> str:
    if value is None:
        return "—"
    return LABELS.get(domain, {}).get(value, (value, "neutral"))[0]


def tone(domain: str, value: str | None) -> str:
    if value is None:
        return "neutral"
    return LABELS.get(domain, {}).get(value, (value, "neutral"))[1]


def options(domain: str) -> list[str]:
    return list(LABELS[domain].keys())


def labeler(domain: str) -> Callable[[str], str]:
    """``format_func`` for st.selectbox / st.radio / st.pills."""
    return lambda value: label(domain, value)
