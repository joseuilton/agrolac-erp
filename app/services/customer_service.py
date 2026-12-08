"""CAD-CLI — customers (CRUD + credit position CAD-CLI-06)."""

from __future__ import annotations

from app.core import audit, fmt, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import normalize_document, validate
from app.repositories import base_repo, customer_repo
from app.schemas.master_data import CustomerIn
from app.services import crud, lookup_service

WALK_IN_CUSTOMER_ID = 1
ROLES_EDIT = ("manager", "sales")
ROLES_VIEW = ("manager", "sales", "finance", "production")


@require_role(*ROLES_VIEW)
def list_customers(search: str | None = None, type_: str | None = None, city: str | None = None,
                   route_id: int | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return customer_repo.list_customers(uow, search, type_, city, route_id, active)


@require_role(*ROLES_VIEW)
def get_customer(customer_id: int) -> dict:
    with read() as uow:
        return base_repo.get(uow, "customer", customer_id)


@require_role(*ROLES_VIEW)
def list_cities() -> list[str]:
    with read() as uow:
        return customer_repo.cities(uow)


def _prepare(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(CustomerIn, data)
    values = dto.model_dump()
    values["document"] = normalize_document(dto.document)
    if base_repo.exists_other(uow, "customer", "document", values["document"], exclude_id):
        raise ValidationError("Já existe um cliente com este CPF/CNPJ.", {"document": "duplicado"})
    if dto.route_id is not None:
        route = base_repo.get(uow, "route", dto.route_id)
        if route["type"] != "delivery":
            raise ValidationError("A rota do cliente deve ser uma rota de entrega.")
    return values


@require_role(*ROLES_EDIT)
def create_customer(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _prepare(uow, data, None)
        values["created_by"] = current_user_id()
        customer_id = uow.insert("customer", values)
        audit.log(uow, "create", "customer", customer_id, {"name": values["name"]})
    lookup_service.invalidate()
    return customer_id


@require_role(*ROLES_EDIT)
def update_customer(customer_id: int, data: dict) -> None:
    if customer_id == WALK_IN_CUSTOMER_ID:
        raise BusinessRuleError("RN04", "O cliente 'Consumidor final' é do sistema e não pode ser alterado.")
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "customer", customer_id, lock=True)
        values = _prepare(uow, data, customer_id)
        base_repo.update_stamped(uow, "customer", customer_id, values, current_user_id())
        audit.log(uow, "update", "customer", customer_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES_EDIT)
def remove_customer(customer_id: int) -> str:
    if customer_id == WALK_IN_CUSTOMER_ID:
        raise BusinessRuleError("RN04", "O cliente 'Consumidor final' é do sistema e não pode ser removido.")
    with UnitOfWork() as uow:
        result = crud.remove(uow, "customer", customer_id, customer_repo.REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_customer(customer_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "customer", customer_id)
    lookup_service.invalidate()


@require_role(*ROLES_VIEW)
def credit_position(customer_id: int) -> dict:
    """CAD-CLI-06 — limit, open amount, available credit and block status (RN23/RN24)."""
    with read() as uow:
        return credit_position_in(uow, customer_id)


def credit_position_in(uow: UnitOfWork, customer_id: int) -> dict:
    tolerance = settings.get_int("finance.overdue_tolerance_days", 5, uow=uow)
    pos = customer_repo.credit_position(uow, customer_id, tolerance, fmt.today())
    pos["available"] = pos["credit_limit"] - pos["open_amount"]
    pos["blocked_for_installments"] = pos["blocking_titles"] > 0
    pos["tolerance_days"] = tolerance
    return pos


@require_role(*ROLES_VIEW)
def purchase_history(customer_id: int) -> dict:
    with read() as uow:
        return customer_repo.purchase_history(uow, customer_id)
