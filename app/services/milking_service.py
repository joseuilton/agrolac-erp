"""REB-01..03 — herd milking (own milk becomes a ``milk_receipt`` with source='own')."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import milk_repo, milking_repo
from app.schemas.purchasing import MilkingShiftIn
from app.services import stock_core

ROLES = ("manager", "production")


@require_role(*ROLES)
def register_shift(milking_date: date, shift: str, readings: list[dict], temperature_c=None,
                   acidity_dornic=None, fat_pct=None, antibiotic_test: str = "not_tested") -> dict:
    """REB-01 — register the whole shift at once.

    Creates one ``milk_receipt`` (source='own'), one ``milking`` row per animal and the
    stock entry of raw milk at ``milk.own_reference_cost`` (RN09/D11).
    Returns ``{"milk_receipt_id", "total_liters", "animals", "avg_per_animal", "status"}``.
    """
    dto = validate(MilkingShiftIn, dict(
        milking_date=milking_date, shift=shift, readings=readings, temperature_c=temperature_c,
        acidity_dornic=acidity_dornic, fat_pct=fat_pct, antibiotic_test=antibiotic_test,
    ))
    check_operation_date(dto.milking_date, label="Data da ordenha")
    filled = [r for r in dto.readings if r.liters is not None and r.liters > 0]
    if not filled:
        raise ValidationError("Informe os litros de ao menos um animal.")
    ids = [r.animal_id for r in filled]
    if len(set(ids)) != len(ids):
        raise ValidationError("Há animais repetidos na folha de ordenha.")

    with UnitOfWork() as uow:
        max_liters = settings.get_decimal("milking.max_liters_per_animal", "40", uow=uow)
        animals = {a["id"]: a for a in milking_repo.animals_by_ids(uow, ids)}
        for r in filled:
            animal = animals.get(r.animal_id)
            if animal is None or not animal["active"]:
                raise BusinessRuleError("RN12", "Animal não encontrado ou inativo na folha de ordenha.")
            if animal["status"] != "lactating":
                raise BusinessRuleError("RN12", f"O animal {animal['tag']} não está em lactação.")
            if r.liters > max_liters:
                raise BusinessRuleError(
                    "RN12", f"Brinco {animal['tag']}: {fmt.num(r.liters, 1)} L passa do máximo de "
                            f"{fmt.num(max_liters, 0)} L por turno.")
        dup = milking_repo.already_milked(uow, dto.milking_date, dto.shift, ids)
        if dup:
            tags = ", ".join(d["tag"] for d in dup)
            raise BusinessRuleError("RN12", f"Ordenha já registrada neste turno para os brincos: {tags}.")

        for r in filled:  # milk_receipt/milking store 2 decimals: round first so ledger and herd agree
            r.liters = fmt.to_decimal(r.liters, 2)
        total = sum((r.liters for r in filled), Decimal("0"))
        price = settings.get_decimal("milk.own_reference_cost", "1.80", uow=uow)
        rejected = dto.antibiotic_test == "positive"
        received_at = datetime.combine(dto.milking_date, fmt.now().timetz())
        receipt_id = milk_repo.insert_receipt(uow, {
            "received_at": received_at,
            "reference_date": dto.milking_date,
            "shift": dto.shift,
            "source": "own",
            "liters": total,
            "temperature_c": dto.temperature_c,
            "acidity_dornic": dto.acidity_dornic,
            "fat_pct": dto.fat_pct,
            "antibiotic_test": dto.antibiotic_test,
            "status": "rejected" if rejected else "approved",
            "rejection_reason": "Antibiótico positivo" if rejected else None,
            "price_per_liter": price,
            "total_amount": Decimal("0") if rejected else fmt.money(total * price),
            "created_by": current_user_id(),
        })
        for r in filled:
            milking_repo.insert_milking(uow, {
                "milking_date": dto.milking_date,
                "shift": dto.shift,
                "animal_id": r.animal_id,
                "liters": fmt.to_decimal(r.liters, 2),
                "milk_receipt_id": receipt_id,
                "created_by": current_user_id(),
            })
        if not rejected:
            stock_core.add_movement(
                uow,
                product_id=milk_repo.raw_milk_product_id(uow),
                type="milk_receipt",
                quantity=total,
                unit_cost=price,
                update_average_cost=True,
                moved_at=received_at,
                milk_receipt_id=receipt_id,
            )
        audit.log(uow, "create", "milk_receipt", receipt_id,
                  {"source": "own", "shift": dto.shift, "liters": total, "animals": len(filled)})

    return {
        "milk_receipt_id": receipt_id,
        "total_liters": total,
        "animals": len(filled),
        "avg_per_animal": fmt.to_decimal(total / len(filled), 2),
        "status": "rejected" if rejected else "approved",
    }


@require_role("manager")
def cancel_shift(milk_receipt_id: int, reason: str) -> None:
    """REB-02 — cancel a shift: reverses the milk entry (if still in stock) and the milkings."""
    if not reason or not reason.strip():
        raise ValidationError("Informe o motivo do cancelamento.")
    with UnitOfWork() as uow:
        receipt = milking_repo.lock_receipt(uow, milk_receipt_id)
        if receipt["source"] != "own":
            raise BusinessRuleError("RN03", "Esta entrada não é de ordenha própria. Cancele pela Recepção de leite.")
        if receipt["status"] == "canceled":
            raise BusinessRuleError("RN03", "Esta ordenha já está cancelada.")
        if receipt["status"] == "approved":
            try:
                stock_core.reverse_origin(uow, "milk_receipt_id", milk_receipt_id, reason.strip(),
                                          update_average_cost=True)
            except BusinessRuleError as exc:
                raise BusinessRuleError(
                    "RN19", "Não é possível cancelar: o leite deste turno já foi usado na produção. " + exc.message
                ) from None
        uow.update("milk_receipt", milk_receipt_id, {
            "status": "canceled", "canceled_at": fmt.now(), "canceled_by": current_user_id(),
            "cancel_reason": reason.strip(),
        })
        milking_repo.cancel_milkings(uow, milk_receipt_id)
        audit.log(uow, "cancel", "milk_receipt", milk_receipt_id, {"reason": reason.strip(), "source": "own"})


@require_role(*ROLES)
def milking_sheet(milking_date: date, shift: str) -> dict:
    """REB-03 — animals for the sheet: lactating animals, 7-day average and current reading."""
    with read() as uow:
        rows = milking_repo.sheet(uow, milking_date, shift)
    done = [r for r in rows if r["milked_liters"] is not None]
    return {
        "rows": rows,
        "already_registered": bool(done),
        "registered_liters": sum((r["milked_liters"] for r in done), Decimal("0")),
    }


@require_role(*ROLES)
def list_shifts(start: date, end: date) -> list[dict]:
    """Own-milk receipts (one per shift) in the period."""
    with read() as uow:
        return milking_repo.shift_receipts(uow, start, end)


@require_role(*ROLES)
def list_milkings(start: date, end: date, animal_id: int | None = None, shift: str | None = None) -> list[dict]:
    with read() as uow:
        return milking_repo.list_milkings(uow, start, end, animal_id, shift)


@require_role(*ROLES)
def production_by_animal(start: date, end: date) -> list[dict]:
    with read() as uow:
        return milking_repo.production_by_animal(uow, start, end)


@require_role(*ROLES)
def daily_totals(start: date, end: date) -> list[dict]:
    with read() as uow:
        return milking_repo.daily_totals(uow, start, end)
