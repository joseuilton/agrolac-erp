"""CAD-ANI — herd animals (CRUD, status change CAD-ANI-06, milk production per animal)."""

from __future__ import annotations

from datetime import date

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import ValidationError
from app.core.fmt import today
from app.core.validation import validate
from app.repositories import animal_repo, base_repo
from app.schemas.master_data import AnimalIn
from app.services import crud, lookup_service

ROLES = ("manager", "production")
STATUSES = ("lactating", "dry", "heifer", "culled")


@require_role(*ROLES)
def list_animals(search: str | None = None, status: str | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return animal_repo.list_animals(uow, search, status, active, today())


@require_role(*ROLES)
def get_animal(animal_id: int) -> dict:
    with read() as uow:
        return base_repo.get(uow, "animal", animal_id)


def _prepare(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(AnimalIn, data)
    if base_repo.exists_other(uow, "animal", "tag", dto.tag, exclude_id):
        raise ValidationError("Já existe um animal com este brinco.", {"tag": "duplicado"})
    if dto.birth_date and dto.birth_date > today():
        raise ValidationError("A data de nascimento não pode ser futura.")
    if dto.last_calving_date and dto.last_calving_date > today():
        raise ValidationError("A data do último parto não pode ser futura.")
    if dto.birth_date and dto.last_calving_date and dto.last_calving_date < dto.birth_date:
        raise ValidationError("O último parto não pode ser anterior ao nascimento.")
    values = dto.model_dump()
    if dto.status == "culled":
        values["active"] = False
    return values


@require_role(*ROLES)
def create_animal(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _prepare(uow, data, None)
        values["created_by"] = current_user_id()
        animal_id = uow.insert("animal", values)
        audit.log(uow, "create", "animal", animal_id, {"tag": values["tag"]})
    lookup_service.invalidate()
    return animal_id


@require_role(*ROLES)
def update_animal(animal_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "animal", animal_id, lock=True)
        values = _prepare(uow, data, animal_id)
        base_repo.update_stamped(uow, "animal", animal_id, values, current_user_id())
        audit.log(uow, "update", "animal", animal_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES)
def change_status(animal_id: int, status: str, on_date: date | None = None) -> None:
    """CAD-ANI-06 — e.g. lactating → dry. 'culled' also deactivates the animal."""
    if status not in STATUSES:
        raise ValidationError("Situação inválida.")
    on_date = on_date or today()
    if on_date > today():
        raise ValidationError("A data da mudança não pode ser futura.")
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "animal", animal_id, lock=True)
        if before["status"] == status:
            raise ValidationError("O animal já está nesta situação.")
        values: dict = {"status": status}
        if status == "lactating" and before["status"] in ("dry", "heifer"):
            values["last_calving_date"] = on_date  # back to lactation = new calving
        if status == "culled":
            values["active"] = False
        base_repo.update_stamped(uow, "animal", animal_id, values, current_user_id())
        audit.log(uow, "update", "animal", animal_id,
                  {"status": {"before": before["status"], "after": status}, "on_date": on_date})
    lookup_service.invalidate()


@require_role(*ROLES)
def remove_animal(animal_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "animal", animal_id, animal_repo.REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES)
def reactivate_animal(animal_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "animal", animal_id)
    lookup_service.invalidate()


@require_role(*ROLES)
def milk_by_animal(animal_id: int, days: int = 30) -> list[dict]:
    """Daily liters (morning/afternoon/total) for the last ``days`` days."""
    days = max(1, min(int(days), 365))
    with read() as uow:
        return animal_repo.milk_by_day(uow, animal_id, days, today())
