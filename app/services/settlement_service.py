"""CMP-08a..e — producer settlements (fechamento quinzenal, RN10/RN11)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.repositories import settlement_repo
from app.services import finance_core

ROLES = ("manager", "finance")
ZERO = Decimal("0")


def _compute(receipts: list[dict], fat_min: Decimal, bonus_per_liter: Decimal) -> dict:
    approved = [r for r in receipts if r["status"] == "approved"]
    rejected = [r for r in receipts if r["status"] == "rejected"]
    approved_liters = sum((r["liters"] for r in approved), ZERO)
    rejected_liters = sum((r["liters"] for r in rejected), ZERO)
    base = fmt.money(sum((r["total_amount"] for r in approved), ZERO))
    with_fat = [r for r in approved if r["fat_pct"] is not None]
    fat_liters = sum((r["liters"] for r in with_fat), ZERO)
    raw_avg = sum((r["fat_pct"] * r["liters"] for r in with_fat), ZERO) / fat_liters if fat_liters else None
    avg_fat = fmt.to_decimal(raw_avg, 2) if raw_avg is not None else None  # stored/displayed value
    # RN10 is decided on the exact weighted average (3.495 % must not round up to 3.50 %)
    bonus = fmt.money(approved_liters * bonus_per_liter) if raw_avg is not None and raw_avg >= fat_min else ZERO
    return {
        "approved_liters": approved_liters,
        "rejected_liters": rejected_liters,
        "avg_fat_pct": avg_fat,
        "base_amount": base,
        "bonus_amount": bonus,
        "total_amount": base + bonus,
        "receipts": receipts,
        "receipt_ids": [r["id"] for r in receipts],
    }


def _validate_period(start: date, end: date) -> None:
    if start is None or end is None:
        raise ValidationError("Informe o período do fechamento.")
    if end < start:
        raise ValidationError("A data final do período não pode ser anterior à inicial.")
    if end > fmt.today():
        raise BusinessRuleError("RN35", "O período do fechamento não pode terminar no futuro.")


def _preview_in(uow: UnitOfWork, start: date, end: date, supplier_id: int | None, lock: bool = False) -> list[dict]:
    fat_min = settings.get_decimal("milk.fat_bonus_min", "3.5", uow=uow)
    bonus = settings.get_decimal("milk.bonus_per_liter", "0.05", uow=uow)
    receipts = settlement_repo.open_receipts(uow, start, end, supplier_id, lock=lock)
    grouped: dict[int, list[dict]] = defaultdict(list)
    for r in receipts:
        grouped[r["supplier_id"]].append(r)
    if not grouped:
        return []
    producers = {p["id"]: p for p in settlement_repo.producers(uow, list(grouped))}
    result = []
    for sid, items in grouped.items():
        calc = _compute(items, fat_min, bonus)
        p = producers[sid]
        calc.update(supplier_id=sid, supplier_name=p["name"], city=p["city"], pix_key=p["pix_key"],
                    fat_bonus_min=fat_min, bonus_per_liter=bonus,
                    has_overlap=settlement_repo.overlapping(uow, sid, start, end) is not None)
        result.append(calc)
    return sorted(result, key=lambda r: r["supplier_name"])


@require_role(*ROLES)
def preview(period_start: date, period_end: date, supplier_id: int | None = None) -> list[dict]:
    """CMP-08a — per-producer preview (nothing is written)."""
    _validate_period(period_start, period_end)
    with read() as uow:
        return _preview_in(uow, period_start, period_end, supplier_id)


@require_role(*ROLES)
def confirm(supplier_id: int, period_start: date, period_end: date, due_date: date,
            notes: str | None = None) -> dict:
    """CMP-08b — confirm a producer settlement and generate the payable. Returns {id, total_amount}."""
    _validate_period(period_start, period_end)
    if due_date is None or due_date < fmt.today():
        raise ValidationError("O vencimento do pagamento deve ser hoje ou uma data futura.")
    with UnitOfWork() as uow:
        # lock the producer first so two concurrent confirms cannot both pass the overlap check
        uow.one_or_404("select id from supplier where id = :id for update", "Produtor não encontrado.", id=supplier_id)
        overlap = settlement_repo.overlapping(uow, supplier_id, period_start, period_end)
        if overlap:
            raise BusinessRuleError(
                "RN11", f"Já existe fechamento confirmado deste produtor de {fmt.date_br(overlap['period_start'])} "
                        f"a {fmt.date_br(overlap['period_end'])}, sobrepondo o período.")
        rows = _preview_in(uow, period_start, period_end, supplier_id, lock=True)
        if not rows:
            raise BusinessRuleError("RN11", "Não há entradas em aberto deste produtor no período.")
        calc = rows[0]
        settlement_id = settlement_repo.insert_settlement(uow, {
            "supplier_id": supplier_id,
            "period_start": period_start,
            "period_end": period_end,
            "approved_liters": calc["approved_liters"],
            "rejected_liters": calc["rejected_liters"],
            "avg_fat_pct": calc["avg_fat_pct"],
            "base_amount": calc["base_amount"],
            "bonus_amount": calc["bonus_amount"],
            "total_amount": calc["total_amount"],
            "due_date": due_date,
            "status": "confirmed",
            "notes": notes,
            "created_by": current_user_id(),
        })
        settlement_repo.link_receipts(uow, settlement_id, calc["receipt_ids"])
        if calc["total_amount"] > 0:
            finance_core.create_payable(
                uow,
                description=f"Leite de {calc['supplier_name']} – {fmt.date_br(period_start)} a {fmt.date_br(period_end)}",
                amount=calc["total_amount"],
                due_date=due_date,
                source="producer_settlement",
                category_code="MILK_PRODUCER",
                supplier_id=supplier_id,
                settlement_id=settlement_id,
            )
        audit.log(uow, "create", "producer_settlement", settlement_id,
                  {"supplier": calc["supplier_name"], "total": calc["total_amount"],
                   "receipts": len(calc["receipt_ids"])})
        return {"id": settlement_id, "total_amount": calc["total_amount"]}


@require_role(*ROLES)
def cancel(settlement_id: int, reason: str) -> None:
    """CMP-08c — cancel a settlement whose payable is still open; receipts are released."""
    if not reason or not reason.strip():
        raise ValidationError("Informe o motivo do cancelamento.")
    reason = reason.strip()
    with UnitOfWork() as uow:
        settlement = settlement_repo.lock_settlement(uow, settlement_id)
        if settlement["status"] == "canceled":
            raise BusinessRuleError("RN03", "Este fechamento já está cancelado.")
        for ap in settlement_repo.payables(uow, settlement_id):
            if ap["status"] == "paid":
                raise BusinessRuleError("RN11", "O pagamento deste fechamento já foi feito. "
                                                "Estorne o pagamento no Financeiro antes de cancelar.")
            finance_core.cancel_title(uow, "payable", ap["id"], f"Fechamento cancelado: {reason}")
        settlement_repo.unlink_receipts(uow, settlement_id)
        uow.update("producer_settlement", settlement_id, {
            "status": "canceled", "canceled_at": fmt.now(), "canceled_by": current_user_id(),
            "cancel_reason": reason,
        })
        audit.log(uow, "cancel", "producer_settlement", settlement_id, {"reason": reason})


@require_role(*ROLES)
def list_settlements(start: date, end: date, supplier_id: int | None = None, status: str | None = None) -> list[dict]:
    """CMP-08d."""
    with read() as uow:
        return settlement_repo.list_settlements(uow, start, end, supplier_id, status)


@require_role(*ROLES)
def get_settlement(settlement_id: int) -> dict:
    with read() as uow:
        s = settlement_repo.get_settlement(uow, settlement_id)
        s["receipts"] = settlement_repo.settlement_receipts(uow, settlement_id)
        return s


@require_role(*ROLES)
def statement(settlement_id: int) -> bytes:
    """CMP-08e — producer statement PDF."""
    from app.reports.producer_statement import build_producer_statement

    data = get_settlement(settlement_id)
    return build_producer_statement(data)
