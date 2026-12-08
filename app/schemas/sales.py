"""DTOs for sales and logistics."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

PaymentMethod = Literal["cash", "pix", "debit_card", "credit_card", "bank_slip"]


class _Base(BaseModel):
    model_config = {"str_strip_whitespace": True}

    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and v.strip() == "" else v


class SaleItemIn(_Base):
    product_id: int = Field(title="Produto")
    quantity: Decimal = Field(title="Quantidade", gt=0)
    discount_pct: Decimal = Field(Decimal("0"), title="Desconto (%)", ge=0, le=100)


class OrderIn(_Base):
    customer_id: int = Field(title="Cliente")
    items: list[SaleItemIn] = Field(title="Itens", min_length=1)
    payment_terms: Literal["cash", "installments"] = Field(title="Condição")
    payment_method: PaymentMethod = Field(title="Forma de pagamento")
    installments: int = Field(1, title="Parcelas", ge=1, le=12)
    term_days: int | None = Field(None, title="Prazo (dias)", ge=0, le=180)
    notes: str | None = Field(None, title="Observação", max_length=500)

    @field_validator("items")
    @classmethod
    def _unique(cls, v):
        ids = [i.product_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("produto repetido nos itens; some as quantidades em uma linha")
        return v


class CounterSaleIn(_Base):
    items: list[SaleItemIn] = Field(title="Itens", min_length=1)
    payment_method: Literal["cash", "pix", "debit_card", "credit_card"] = Field(title="Forma de pagamento")
    amount_received: Decimal | None = Field(None, title="Valor recebido", ge=0)
    customer_id: int | None = Field(None, title="Cliente")
    financial_account_id: int | None = Field(None, title="Conta financeira")
    discount_pct: Decimal = Field(Decimal("0"), title="Desconto (%)", ge=0, le=100)

    @field_validator("items")
    @classmethod
    def _unique(cls, v):
        ids = [i.product_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("produto repetido nos itens")
        return v


class ReturnItemIn(_Base):
    sale_item_id: int = Field(title="Item")
    batch_id: int = Field(title="Lote")
    quantity: Decimal = Field(title="Quantidade", gt=0)


class ReturnIn(_Base):
    sale_id: int = Field(title="Venda")
    items: list[ReturnItemIn] = Field(title="Itens devolvidos", min_length=1)
    reason: Literal["damaged", "expired", "customer_refusal", "order_error", "other"] = Field(title="Motivo")
    refund_method: Literal["deduction", "refund"] = Field(title="Tratamento financeiro")
    financial_account_id: int | None = Field(None, title="Conta financeira")
    notes: str | None = Field(None, title="Observação", max_length=500)


class TripIn(_Base):
    type: Literal["collection", "delivery"] = Field(title="Tipo")
    trip_date: date = Field(title="Data")
    route_id: int = Field(title="Rota")
    vehicle_id: int = Field(title="Veículo")
    driver_id: int = Field(title="Motorista")
    start_km: Decimal | None = Field(None, title="Km inicial", ge=0)


class CompleteTripIn(_Base):
    end_km: Decimal = Field(title="Km final", ge=0)
    fuel_cost: Decimal = Field(Decimal("0"), title="Combustível (R$)", ge=0)
    other_expenses: Decimal = Field(Decimal("0"), title="Outras despesas (R$)", ge=0)
    notes: str | None = Field(None, title="Observação", max_length=500)
