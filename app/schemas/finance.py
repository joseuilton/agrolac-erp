"""DTOs for the finance module."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class _Base(BaseModel):
    model_config = {"str_strip_whitespace": True}

    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and v.strip() == "" else v


class ManualPayableIn(_Base):
    description: str = Field(title="Descrição", min_length=3, max_length=200)
    supplier_id: int | None = Field(None, title="Fornecedor")
    category_id: int = Field(title="Categoria")
    amount: Decimal = Field(title="Valor total", gt=0)
    issue_date: date = Field(title="Emissão")
    first_due_date: date = Field(title="1º vencimento")
    installments: int = Field(1, title="Parcelas", ge=1, le=24)
    interval_days: int = Field(30, title="Intervalo entre parcelas (dias)", ge=1, le=365)



class ManualReceivableIn(_Base):
    description: str = Field(title="Descrição", min_length=3, max_length=200)
    customer_id: int = Field(title="Cliente")
    category_id: int = Field(title="Categoria")
    amount: Decimal = Field(title="Valor total", gt=0)
    issue_date: date = Field(title="Emissão")
    first_due_date: date = Field(title="1º vencimento")
    installments: int = Field(1, title="Parcelas", ge=1, le=24)
    interval_days: int = Field(30, title="Intervalo entre parcelas (dias)", ge=1, le=365)



class SettlementIn(_Base):
    on_date: date = Field(title="Data")
    financial_account_id: int = Field(title="Conta financeira")
    interest: Decimal = Field(Decimal("0"), title="Juros", ge=0)
    discount: Decimal = Field(Decimal("0"), title="Desconto", ge=0)


class TransferIn(_Base):
    from_account_id: int = Field(title="Conta de origem")
    to_account_id: int = Field(title="Conta de destino")
    amount: Decimal = Field(title="Valor", gt=0)
    on_date: date = Field(title="Data")
    description: str | None = Field(None, title="Descrição", max_length=200)
