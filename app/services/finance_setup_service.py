"""CAD-CAT / CAD-CFI — financial categories and financial accounts."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import validate
from app.repositories import base_repo, finance_setup_repo
from app.schemas.master_data import CategoryIn, FinancialAccountIn
from app.services import crud, lookup_service

ROLES = ("manager", "finance")


# ------------------------------------------------------------------ categories
@require_role(*ROLES)
def list_categories(type_: str | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return finance_setup_repo.list_categories(uow, type_, active)


def _category_values(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(CategoryIn, data)
    if base_repo.exists_other(uow, "financial_category", "name", dto.name, exclude_id):
        raise ValidationError("Já existe uma categoria com este nome.", {"name": "duplicado"})
    return dto.model_dump()


@require_role(*ROLES)
def create_category(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _category_values(uow, data, None)
        values["created_by"] = current_user_id()
        cid = uow.insert("financial_category", values)
        audit.log(uow, "create", "financial_category", cid, {"name": values["name"]})
    lookup_service.invalidate()
    return cid


@require_role(*ROLES)
def update_category(category_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "financial_category", category_id, lock=True)
        values = _category_values(uow, data, category_id)
        if values["type"] != before["type"] and finance_setup_repo.category_in_use(uow, category_id):
            raise BusinessRuleError("RN04", "O tipo da categoria não pode mudar: ela já possui lançamentos.")
        if before["code"] and values["type"] != before["type"]:
            raise BusinessRuleError("RN04", "Categorias do sistema não podem mudar de tipo.")
        base_repo.update_stamped(uow, "financial_category", category_id, values, current_user_id())
        audit.log(uow, "update", "financial_category", category_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES)
def remove_category(category_id: int) -> str:
    with UnitOfWork() as uow:
        cat = base_repo.get(uow, "financial_category", category_id)
        if cat["code"]:
            raise BusinessRuleError("RN04", "Categoria do sistema (usada pelas integrações) não pode ser removida.")
        result = crud.remove(uow, "financial_category", category_id, finance_setup_repo.CATEGORY_REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES)
def reactivate_category(category_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "financial_category", category_id)
    lookup_service.invalidate()


# ------------------------------------------------------------------ accounts
@require_role(*ROLES)
def list_accounts(active: bool | None = True) -> list[dict]:
    with read() as uow:
        return finance_setup_repo.list_accounts(uow, active)


def _account_values(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(FinancialAccountIn, data)
    if base_repo.exists_other(uow, "financial_account", "name", dto.name, exclude_id):
        raise ValidationError("Já existe uma conta com este nome.", {"name": "duplicado"})
    return dto.model_dump()


@require_role(*ROLES)
def create_account(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _account_values(uow, data, None)
        values["created_by"] = current_user_id()
        aid = uow.insert("financial_account", values)
        audit.log(uow, "create", "financial_account", aid, {"name": values["name"]})
    lookup_service.invalidate()
    return aid


@require_role(*ROLES)
def update_account(account_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "financial_account", account_id, lock=True)
        values = _account_values(uow, data, account_id)
        if finance_setup_repo.account_has_entries(uow, account_id) and (
            values["opening_balance"] != before["opening_balance"]
            or values["opening_balance_date"] != before["opening_balance_date"]
        ):
            raise BusinessRuleError(
                "RN04", "O saldo inicial só pode ser alterado enquanto a conta não tiver lançamentos."
            )
        base_repo.update_stamped(uow, "financial_account", account_id, values, current_user_id())
        audit.log(uow, "update", "financial_account", account_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES)
def remove_account(account_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "financial_account", account_id, finance_setup_repo.ACCOUNT_REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES)
def reactivate_account(account_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "financial_account", account_id)
    lookup_service.invalidate()
