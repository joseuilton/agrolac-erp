"""Shared master-data operations: remove (delete or deactivate, RN04) and reactivate."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id
from app.core.db import UnitOfWork
from app.repositories import base_repo


def remove(uow: UnitOfWork, table: str, row_id: int, references: list[tuple[str, str]]) -> str:
    """RN04: hard delete when never referenced, otherwise deactivate.

    Returns ``"deleted"`` or ``"deactivated"``.
    """
    before = base_repo.get(uow, table, row_id, lock=True)
    if base_repo.count_references(uow, references, row_id) == 0:
        base_repo.delete(uow, table, row_id)
        audit.log(uow, "delete", table, row_id, {"before": before})
        return "deleted"
    base_repo.set_active(uow, table, row_id, False, current_user_id())
    audit.log(uow, "deactivate", table, row_id)
    return "deactivated"


def reactivate(uow: UnitOfWork, table: str, row_id: int) -> None:
    base_repo.get(uow, table, row_id, lock=True)
    base_repo.set_active(uow, table, row_id, True, current_user_id())
    audit.log(uow, "reactivate", table, row_id)


def removal_message(result: str, name: str) -> str:
    if result == "deleted":
        return f"{name} excluído."
    return f"{name} possui movimentações e foi inativado (o histórico foi mantido)."


def changed_fields(before: dict, after: dict) -> dict:
    return {k: {"before": before.get(k), "after": v} for k, v in after.items() if before.get(k) != v}
