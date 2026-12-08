"""DTOs for master data. ``title`` is the Portuguese label used in error messages."""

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


class CustomerIn(_Base):
    type: Literal["wholesale", "retail"] = Field(title="Tipo")
    name: str = Field(title="Nome", min_length=2, max_length=150)
    trade_name: str | None = Field(None, title="Nome fantasia", max_length=150)
    document: str | None = Field(None, title="CPF/CNPJ")
    phone: str | None = Field(None, title="Telefone", max_length=30)
    email: str | None = Field(None, title="E-mail", max_length=120)
    address: str | None = Field(None, title="Endereço", max_length=200)
    district: str | None = Field(None, title="Bairro", max_length=80)
    city: str = Field("Venturosa", title="Cidade", min_length=2, max_length=80)
    state: str = Field("PE", title="UF", min_length=2, max_length=2)
    route_id: int | None = Field(None, title="Rota de entrega")
    credit_limit: Decimal = Field(Decimal("0"), title="Limite de crédito", ge=0)
    payment_term_days: int = Field(0, title="Prazo de pagamento (dias)", ge=0, le=120)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if v and "@" not in v:
            raise ValueError("e-mail inválido")
        return v.lower() if v else v

    @field_validator("state")
    @classmethod
    def _state(cls, v):
        return v.upper()


class SupplierIn(_Base):
    type: Literal["milk_producer", "milk_supplier", "inputs", "services"] = Field(title="Tipo")
    name: str = Field(title="Nome", min_length=2, max_length=150)
    document: str | None = Field(None, title="CPF/CNPJ")
    phone: str | None = Field(None, title="Telefone", max_length=30)
    email: str | None = Field(None, title="E-mail", max_length=120)
    address: str | None = Field(None, title="Endereço", max_length=200)
    city: str = Field("Venturosa", title="Cidade", min_length=2, max_length=80)
    state: str = Field("PE", title="UF", min_length=2, max_length=2)
    pix_key: str | None = Field(None, title="Chave Pix", max_length=120)
    base_price_per_liter: Decimal | None = Field(None, title="Preço base por litro", ge=0)
    route_id: int | None = Field(None, title="Linha de coleta")
    payment_term_days: int = Field(0, title="Prazo de pagamento (dias)", ge=0, le=120)

    @field_validator("state")
    @classmethod
    def _state(cls, v):
        return v.upper()


class ProductIn(_Base):
    code: str = Field(title="Código", min_length=2, max_length=20)
    name: str = Field(title="Nome", min_length=2, max_length=120)
    category: Literal["raw_material", "production_input", "herd_input", "finished_good", "by_product"] = Field(
        title="Categoria")
    unit: Literal["L", "kg", "un"] = Field(title="Unidade")
    shelf_life_days: int | None = Field(None, title="Validade (dias)", gt=0, le=3650)
    wholesale_price: Decimal | None = Field(None, title="Preço de atacado", ge=0)
    retail_price: Decimal | None = Field(None, title="Preço de varejo", ge=0)
    unit_weight_kg: Decimal = Field(Decimal("1"), title="Peso por unidade (kg)", gt=0)
    min_stock: Decimal = Field(Decimal("0"), title="Estoque mínimo", ge=0)

    @field_validator("code")
    @classmethod
    def _code(cls, v):
        return v.upper()


class RecipeItemIn(_Base):
    input_id: int = Field(title="Insumo")
    quantity: Decimal = Field(title="Quantidade", gt=0)


class RecipeIn(_Base):
    product_id: int = Field(title="Produto")
    raw_material_id: int = Field(title="Matéria-prima")
    base_quantity: Decimal = Field(Decimal("100"), title="Quantidade-base", gt=0)
    expected_yield: Decimal = Field(title="Rendimento esperado", gt=0)
    by_product_id: int | None = Field(None, title="Subproduto")
    expected_by_product: Decimal | None = Field(None, title="Subproduto esperado", ge=0)
    notes: str | None = Field(None, title="Observação", max_length=1000)
    items: list[RecipeItemIn] = Field(default_factory=list, title="Insumos")


class AnimalIn(_Base):
    tag: str = Field(title="Brinco", min_length=1, max_length=20)
    name: str | None = Field(None, title="Nome", max_length=60)
    breed: str | None = Field(None, title="Raça", max_length=60)
    birth_date: date | None = Field(None, title="Data de nascimento")
    status: Literal["lactating", "dry", "heifer", "culled"] = Field("lactating", title="Situação")
    last_calving_date: date | None = Field(None, title="Último parto")
    notes: str | None = Field(None, title="Observação", max_length=500)


class VehicleIn(_Base):
    plate: str = Field(title="Placa", min_length=7, max_length=8)
    description: str = Field(title="Descrição", min_length=2, max_length=120)
    usage_type: Literal["collection", "delivery", "mixed"] = Field(title="Uso")
    capacity_liters: Decimal | None = Field(None, title="Capacidade (L)", gt=0)
    capacity_kg: Decimal | None = Field(None, title="Capacidade (kg)", gt=0)


class DriverIn(_Base):
    name: str = Field(title="Nome", min_length=2, max_length=120)
    tax_id: str = Field(title="CPF")
    license_number: str = Field(title="CNH", min_length=5, max_length=20)
    phone: str | None = Field(None, title="Telefone", max_length=30)


class RouteIn(_Base):
    name: str = Field(title="Nome", min_length=2, max_length=100)
    type: Literal["collection", "delivery"] = Field(title="Tipo")
    description: str | None = Field(None, title="Descrição", max_length=500)


class CategoryIn(_Base):
    name: str = Field(title="Nome", min_length=2, max_length=100)
    type: Literal["income", "expense"] = Field(title="Tipo")
    group_name: Literal["sales", "raw_material", "inputs", "herd", "logistics", "payroll",
                        "administrative", "taxes", "other"] = Field(title="Grupo")


class FinancialAccountIn(_Base):
    name: str = Field(title="Nome", min_length=2, max_length=100)
    type: Literal["cash", "bank"] = Field(title="Tipo")
    opening_balance: Decimal = Field(Decimal("0"), title="Saldo inicial")
    opening_balance_date: date = Field(title="Data do saldo inicial")
    allow_negative_balance: bool = Field(False, title="Permite saldo negativo")


class UserIn(_Base):
    email: str = Field(title="E-mail", min_length=5, max_length=120)
    name: str = Field(title="Nome", min_length=2, max_length=120)
    role: Literal["admin", "manager", "production", "sales", "finance"] = Field(title="Perfil")
    active: bool = Field(True, title="Ativo")

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if "@" not in v:
            raise ValueError("e-mail inválido")
        return v.lower()
