"""DTOs for herd milking and purchasing (milk receipts, purchases, settlements)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class _Base(BaseModel):
    model_config = {"str_strip_whitespace": True}

    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and v.strip() == "" else v


class MilkingReadingIn(_Base):
    animal_id: int = Field(title="Animal")
    liters: Decimal | None = Field(None, title="Litros", ge=0)


class MilkingShiftIn(_Base):
    milking_date: date = Field(title="Data")
    shift: Literal["morning", "afternoon"] = Field(title="Turno")
    readings: list[MilkingReadingIn] = Field(title="Leituras")
    temperature_c: Decimal | None = Field(None, title="Temperatura (°C)", ge=-5, le=50)
    acidity_dornic: Decimal | None = Field(None, title="Acidez (°D)", ge=0, le=99)
    fat_pct: Decimal | None = Field(None, title="Gordura (%)", ge=0, le=15)
    antibiotic_test: Literal["negative", "positive", "not_tested"] = Field("not_tested", title="Antibiótico")


class MilkReceiptIn(_Base):
    source: Literal["producer", "supplier"] = Field(title="Origem")
    supplier_id: int = Field(title="Produtor/Fornecedor")
    received_at: datetime | None = Field(None, title="Data e hora")
    shift: Literal["morning", "afternoon"] | None = Field(None, title="Turno")
    liters: Decimal = Field(title="Litros", gt=0, le=100000)
    temperature_c: Decimal | None = Field(None, title="Temperatura (°C)", ge=-5, le=50)
    acidity_dornic: Decimal | None = Field(None, title="Acidez (°D)", ge=0, le=99)
    fat_pct: Decimal | None = Field(None, title="Gordura (%)", ge=0, le=15)
    antibiotic_test: Literal["negative", "positive", "not_tested"] = Field(title="Teste de antibiótico")
    price_per_liter: Decimal | None = Field(None, title="Preço por litro", ge=0)
    invoice_number: str | None = Field(None, title="Nº da nota", max_length=40)
    trip_id: int | None = Field(None, title="Viagem de coleta")


class PurchaseItemIn(_Base):
    product_id: int = Field(title="Produto")
    quantity: Decimal = Field(title="Quantidade", gt=0)
    unit_cost: Decimal = Field(title="Custo unitário", ge=0)


class PurchaseOrderIn(_Base):
    supplier_id: int = Field(title="Fornecedor")
    order_date: date = Field(title="Data do pedido")
    expected_date: date | None = Field(None, title="Previsão de entrega")
    payment_terms: Literal["cash", "installments"] = Field(title="Condição")
    installments: int = Field(1, title="Parcelas", ge=1, le=12)
    notes: str | None = Field(None, title="Observação", max_length=500)
    items: list[PurchaseItemIn] = Field(title="Itens", min_length=1)


class ReceiveItemAdjustIn(_Base):
    purchase_item_id: int = Field(title="Item")
    quantity: Decimal = Field(title="Quantidade recebida", gt=0)
    unit_cost: Decimal = Field(title="Custo unitário", ge=0)
