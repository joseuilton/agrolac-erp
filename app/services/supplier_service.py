"""CAD-FOR — suppliers: milk producers, milk suppliers, inputs and services."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import ValidationError
from app.core.validation import normalize_document, validate
from app.repositories import base_repo, supplier_repo
from app.schemas.master_data import SupplierIn
from app.services import crud, lookup_service

ROLES_EDIT = ("manager", "production", "finance")
ROLES_VIEW = ("manager", "production", "finance", "sales")


@require_role(*ROLES_VIEW)
def list_suppliers(search: str | None = None, type_: str | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return supplier_repo.list_suppliers(uow, search, type_, active)


@require_role(*ROLES_VIEW)
def get_supplier(supplier_id: int) -> dict:
    with read() as uow:
        return base_repo.get(uow, "supplier", supplier_id)


def _prepare(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(SupplierIn, data)
    values = dto.model_dump()
    values["document"] = normalize_document(dto.document)
    if base_repo.exists_other(uow, "supplier", "document", values["document"], exclude_id):
        raise ValidationError("Já existe um fornecedor com este CPF/CNPJ.", {"document": "duplicado"})
    if dto.type == "milk_producer":
        if not dto.base_price_per_liter or dto.base_price_per_liter <= 0:
            raise ValidationError("Produtor de leite exige o preço base por litro (maior que zero).",
                                  {"base_price_per_liter": "obrigatório"})
    else:
        values["base_price_per_liter"] = None
    if dto.route_id is not None:
        route = base_repo.get(uow, "route", dto.route_id)
        if route["type"] != "collection":
            raise ValidationError("A linha do fornecedor deve ser uma rota de coleta.")
    return values


@require_role(*ROLES_EDIT)
def create_supplier(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _prepare(uow, data, None)
        values["created_by"] = current_user_id()
        supplier_id = uow.insert("supplier", values)
        audit.log(uow, "create", "supplier", supplier_id, {"name": values["name"], "type": values["type"]})
    lookup_service.invalidate()
    return supplier_id


@require_role(*ROLES_EDIT)
def update_supplier(supplier_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "supplier", supplier_id, lock=True)
        values = _prepare(uow, data, supplier_id)
        # Entries already registered keep their snapshot price (RN09); the log keeps the old price.
        base_repo.update_stamped(uow, "supplier", supplier_id, values, current_user_id())
        audit.log(uow, "update", "supplier", supplier_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES_EDIT)
def remove_supplier(supplier_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "supplier", supplier_id, supplier_repo.REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_supplier(supplier_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "supplier", supplier_id)
    lookup_service.invalidate()
