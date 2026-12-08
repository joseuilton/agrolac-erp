"""Generic SQL helpers for master-data CRUD (docs/02 §4.1)."""

from __future__ import annotations

from typing import Any

from app.core.db import UnitOfWork


def get(uow: UnitOfWork, table: str, row_id: int, lock: bool = False) -> dict:
    return uow.one_or_404(
        f"select * from {table} where id = :id {'for update' if lock else ''}",
        "Registro não encontrado.",
        id=row_id,
    )


def exists_other(uow: UnitOfWork, table: str, column: str, value: Any, exclude_id: int | None) -> bool:
    """Uniqueness check (case-insensitive for text)."""
    if value is None or value == "":
        return False
    return bool(
        uow.scalar(
            f"""select 1 from {table}
                where lower(cast({column} as text)) = lower(cast(:v as text))
                  and (cast(:ex as bigint) is null or id <> :ex) limit 1""",
            v=value,
            ex=exclude_id,
        )
    )


def count_references(uow: UnitOfWork, references: list[tuple[str, str]], row_id: int) -> int:
    """``references`` = [(table, fk_column), ...]. Returns how many rows point to ``row_id``."""
    total = 0
    for table, column in references:
        total += uow.scalar(f"select count(*) from {table} where {column} = :id", id=row_id) or 0
    return total


def delete(uow: UnitOfWork, table: str, row_id: int) -> None:
    uow.execute(f"delete from {table} where id = :id", id=row_id)


def update_stamped(uow: UnitOfWork, table: str, row_id: int, values: dict[str, Any], user_id: int | None) -> None:
    """UPDATE setting ``updated_at = now()`` and ``updated_by``."""
    sets = ", ".join(f"{c} = :{c}" for c in values)
    uow.execute(
        f"update {table} set {sets}{', ' if sets else ''}updated_at = now(), updated_by = :_uid where id = :_id",
        _uid=user_id,
        _id=row_id,
        **values,
    )


def set_active(uow: UnitOfWork, table: str, row_id: int, active: bool, user_id: int | None) -> None:
    uow.execute(
        f"update {table} set active = :a, updated_at = now(), updated_by = :u where id = :id",
        a=active,
        u=user_id,
        id=row_id,
    )
