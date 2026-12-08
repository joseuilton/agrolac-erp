"""DTOs for production orders and inventory operations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class _Base(BaseModel):
    model_config = {"str_strip_whitespace": True}

    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and v.strip() == "" else v


class ProductionOrderIn(_Base):
    product_id: int = Field(title="Produto")
    raw_material_qty: Decimal = Field(title="Quantidade de matéria-prima", gt=0)
    planned_date: date = Field(title="Data planejada")
    notes: str | None = Field(None, title="Observação", max_length=1000)


class CompleteOrderIn(_Base):
    produced_qty: Decimal = Field(title="Quantidade produzida", gt=0)
    by_product_qty: Decimal | None = Field(None, title="Subproduto obtido", ge=0)
    deviation_reason: str | None = Field(None, title="Justificativa do desvio", max_length=1000)


class AdjustmentIn(_Base):
    product_id: int = Field(title="Produto")
    batch_id: int | None = Field(None, title="Lote")
    counted_qty: Decimal = Field(title="Quantidade contada", ge=0)
    reason: str = Field(title="Motivo", min_length=3, max_length=500)


class DiscardIn(_Base):
    product_id: int = Field(title="Produto")
    batch_id: int | None = Field(None, title="Lote")
    quantity: Decimal = Field(title="Quantidade", gt=0)
    reason_code: Literal["expired", "damaged", "quality", "other"] = Field(title="Motivo")
    notes: str | None = Field(None, title="Observação", max_length=500)


class InternalUseIn(_Base):
    product_id: int = Field(title="Insumo")
    quantity: Decimal = Field(title="Quantidade", gt=0)
    use_date: date = Field(title="Data")
    notes: str | None = Field(None, title="Observação", max_length=500)
