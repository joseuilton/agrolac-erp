"""USR-01..04 (users), CAD-PAR (settings) and ADM-01 (audit log)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from app.core import audit, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import validate
from app.repositories import admin_repo, base_repo
from app.schemas.master_data import UserIn


# ------------------------------------------------------------------ users
@require_role()
def list_users(role: str | None = None, active: bool | None = None) -> list[dict]:
    with read() as uow:
        return admin_repo.list_users(uow, role, active)


@require_role()
def create_user(email: str, name: str, role: str) -> int:
    dto = validate(UserIn, {"email": email, "name": name, "role": role, "active": True})
    with UnitOfWork() as uow:
        if base_repo.exists_other(uow, "app_user", "email", dto.email, None):
            raise ValidationError("Este e-mail já está cadastrado.", {"email": "duplicado"})
        user_id = uow.insert("app_user", {"email": dto.email, "name": dto.name, "role": dto.role,
                                          "created_by": current_user_id()})
        audit.log(uow, "create", "app_user", user_id, {"email": dto.email, "role": dto.role})
        return user_id


@require_role()
def update_user(user_id: int, name: str, role: str, active: bool) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "app_user", user_id, lock=True)
        dto = validate(UserIn, {"email": before["email"], "name": name, "role": role, "active": active})
        me = current_user_id()
        if user_id == me and (dto.role != "admin" or not dto.active):
            raise BusinessRuleError("RN02", "Você não pode remover o próprio perfil de administrador nem se inativar.")
        if before["role"] == "admin" and before["active"] and (dto.role != "admin" or not dto.active):
            if admin_repo.active_admins(uow, exclude_id=user_id) == 0:
                raise BusinessRuleError("RN02", "O sistema precisa de pelo menos um administrador ativo.")
        values = {"name": dto.name, "role": dto.role, "active": dto.active}
        base_repo.update_stamped(uow, "app_user", user_id, values, me)
        audit.log(uow, "update", "app_user", user_id,
                  {k: {"before": before[k], "after": v} for k, v in values.items() if before[k] != v})


@require_role()
def deactivate_user(user_id: int) -> None:
    """USR-04 — logical delete (audit log references the user)."""
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "app_user", user_id, lock=True)
        if user_id == current_user_id():
            raise BusinessRuleError("RN02", "Você não pode inativar o próprio usuário.")
        if before["role"] == "admin" and admin_repo.active_admins(uow, exclude_id=user_id) == 0:
            raise BusinessRuleError("RN02", "O sistema precisa de pelo menos um administrador ativo.")
        base_repo.set_active(uow, "app_user", user_id, False, current_user_id())
        audit.log(uow, "deactivate", "app_user", user_id)


# ------------------------------------------------------------------ settings
@require_role("manager")
def list_settings() -> list[dict]:
    with read() as uow:
        return admin_repo.list_settings(uow)


def _normalize_value(value_type: str, raw, key: str) -> str:
    text = "" if raw is None else str(raw).strip()
    if value_type == "number":
        try:
            num = Decimal(text.replace(",", "."))
        except InvalidOperation:
            raise ValidationError(f"{key}: informe um número.") from None
        if num < 0:
            raise ValidationError(f"{key}: o valor não pode ser negativo.")
        return format(num.normalize(), "f")
    if value_type == "boolean":
        if text.lower() in ("1", "true", "sim", "yes"):
            return "true"
        if text.lower() in ("0", "false", "não", "nao", "no"):
            return "false"
        raise ValidationError(f"{key}: use verdadeiro ou falso.")
    return text


@require_role()
def update_settings(changes: dict[str, object]) -> int:
    """CAD-PAR — update several settings at once. Returns how many changed."""
    changed = 0
    with UnitOfWork() as uow:
        for key, raw in changes.items():
            current = admin_repo.get_setting(uow, key, lock=True)
            value = _normalize_value(current["value_type"], raw, key)
            if value == current["value"]:
                continue
            admin_repo.update_setting(uow, key, value, current_user_id())
            audit.log(uow, "update", "setting", None, {"key": key, "before": current["value"], "after": value})
            changed += 1
    settings.invalidate()
    return changed


# ------------------------------------------------------------------ audit
@require_role("manager")
def list_audit(start: date, end: date, user_id: int | None = None, entity: str | None = None,
               action: str | None = None, limit: int = 300) -> list[dict]:
    if end < start:
        raise ValidationError("A data final deve ser maior ou igual à inicial.")
    with read() as uow:
        return admin_repo.list_audit(uow, start, end, user_id, entity, action, min(int(limit), 2000))


@require_role("manager")
def audit_entities() -> list[str]:
    with read() as uow:
        return admin_repo.audit_entities(uow)


@require_role("manager")
def audit_users() -> list[dict]:
    with read() as uow:
        return admin_repo.list_users(uow, None, None)
