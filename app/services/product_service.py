"""CAD-PRO — products (raw material, inputs, finished goods, by-products)."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import validate
from app.repositories import base_repo, product_repo
from app.schemas.master_data import ProductIn
from app.services import crud, lookup_service

ROLES_EDIT = ("manager", "production")
ROLES_VIEW = ("manager", "production", "sales", "finance")


@require_role(*ROLES_VIEW)
def list_products(search: str | None = None, category: str | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return product_repo.list_products(uow, search, category, active)


@require_role(*ROLES_VIEW)
def get_product(product_id: int) -> dict:
    with read() as uow:
        product = base_repo.get(uow, "product", product_id)
        product["has_movements"] = product_repo.has_movements(uow, product_id)
        return product


@require_role(*ROLES_VIEW)
def has_movements(product_id: int) -> bool:
    with read() as uow:
        return product_repo.has_movements(uow, product_id)


def _prepare(uow: UnitOfWork, data: dict, exclude_id: int | None) -> tuple[dict, list[str]]:
    """Returns (values, warnings)."""
    dto = validate(ProductIn, data)
    values = dto.model_dump()
    warnings: list[str] = []
    if base_repo.exists_other(uow, "product", "code", dto.code, exclude_id):
        raise ValidationError("Já existe um produto com este código.", {"code": "duplicado"})
    if base_repo.exists_other(uow, "product", "name", dto.name, exclude_id):
        raise ValidationError("Já existe um produto com este nome.", {"name": "duplicado"})

    tracks_batch = dto.category in ("finished_good", "by_product")
    if tracks_batch and not dto.shelf_life_days:
        raise ValidationError("Produtos acabados e subprodutos exigem a validade em dias.",
                              {"shelf_life_days": "obrigatório"})
    if not tracks_batch:
        values["shelf_life_days"] = None
    if dto.category == "finished_good":
        if not dto.wholesale_price or not dto.retail_price or dto.wholesale_price <= 0 or dto.retail_price <= 0:
            raise ValidationError("Produto acabado exige preço de atacado e de varejo maiores que zero.")
        if dto.retail_price < dto.wholesale_price:
            warnings.append("Atenção: o preço de varejo está menor que o de atacado.")
    else:
        values["wholesale_price"] = None
        values["retail_price"] = None
    return values, warnings


@require_role(*ROLES_EDIT)
def create_product(data: dict) -> dict:
    with UnitOfWork() as uow:
        values, warnings = _prepare(uow, data, None)
        values["created_by"] = current_user_id()
        product_id = uow.insert("product", values)
        audit.log(uow, "create", "product", product_id, {"code": values["code"], "name": values["name"]})
    lookup_service.invalidate()
    return {"id": product_id, "warnings": warnings}


@require_role(*ROLES_EDIT)
def update_product(product_id: int, data: dict) -> dict:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "product", product_id, lock=True)
        values, warnings = _prepare(uow, data, product_id)
        if product_repo.has_movements(uow, product_id) and (
            values["category"] != before["category"] or values["unit"] != before["unit"]
        ):
            raise BusinessRuleError(
                "RN04",
                "Categoria e unidade não podem ser alteradas depois da primeira movimentação de estoque "
                "(mudariam o significado do saldo). Cadastre um novo produto.",
            )
        base_repo.update_stamped(uow, "product", product_id, values, current_user_id())
        audit.log(uow, "update", "product", product_id, crud.changed_fields(before, values))
    lookup_service.invalidate()
    return {"id": product_id, "warnings": warnings}


@require_role(*ROLES_EDIT)
def remove_product(product_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "product", product_id, product_repo.REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_product(product_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "product", product_id)
    lookup_service.invalidate()
