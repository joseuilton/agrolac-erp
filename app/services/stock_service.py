"""EST-01..08 — inventory queries, adjustments, discards and internal use (docs/02 §8)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import ALL, current_user, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, PermissionDenied, ValidationError
from app.core.labels import label
from app.core.validation import check_operation_date, validate
from app.repositories import inventory_repo, stock_repo
from app.schemas.production import AdjustmentIn, DiscardIn, InternalUseIn
from app.services import stock_core

ROLES_EDIT = ("manager", "production")
ZERO = Decimal("0")


# --------------------------------------------------------------------------- queries
@require_role(*ALL)
def balances(categories: list[str] | None = None, search: str | None = None,
             only_below_min: bool = False) -> list[dict]:
    """EST-01 — balance per product with value, below-min flag and coverage days (finished goods)."""
    with read() as uow:
        return inventory_repo.balances(uow, categories, search, only_below_min, fmt.today())


@require_role(*ALL)
def batch_balances(product_id: int | None = None, statuses: list[str] | None = None,
                   only_with_balance: bool = True) -> list[dict]:
    """EST-02 — balance per batch ordered by expiry."""
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow, product_id)
        return inventory_repo.batch_balances(uow, product_id, statuses, only_with_balance, fmt.today())


@require_role(*ALL)
def product_position(product_id: int) -> dict:
    """Product data, current balance and batches with balance (for adjustment/discard forms)."""
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow, product_id)
        product = stock_repo.get_product(uow, product_id)
        product["balance"] = stock_repo.product_balance(uow, product_id)
        product["batches"] = (inventory_repo.batch_balances(uow, product_id, None, True, fmt.today())
                              if product["tracks_batch"] else [])
        return product


@require_role(*ALL)
def ledger(product_id: int, start: date, end: date, type_: str | None = None, limit: int = 1000) -> list[dict]:
    """EST-03 — movements of a product (kardex) with balance after each one."""
    if product_id is None:
        raise ValidationError("Escolha um produto.")
    if end < start:
        raise ValidationError("A data final deve ser maior ou igual à inicial.")
    with read() as uow:
        return inventory_repo.ledger(uow, product_id, start, end, type_, limit)


@require_role(*ALL)
def refresh_expired() -> int:
    """EST-07 — mark expired batches (idempotent)."""
    with UnitOfWork() as uow:
        return stock_core.refresh_expired(uow)


@require_role(*ALL)
def alerts() -> dict:
    """EST-08 — below minimum, expiring soon and expired batches with balance."""
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow)
        days = settings.get_int("stock.expiry_alert_days", 5, uow=uow)
        today = fmt.today()
        return {
            "below_min": inventory_repo.below_min(uow),
            "expiring": inventory_repo.expiring(uow, today, days),
            "expired": inventory_repo.expired_with_balance(uow, today),
            "expiry_alert_days": days,
        }


# --------------------------------------------------------------------------- EST-04
@require_role(*ROLES_EDIT)
def adjust(product_id: int, batch_id: int | None, counted_qty, reason: str) -> dict:
    """EST-04 — inventory count. RN36: reason required; change > 10% needs manager/admin."""
    dto = validate(AdjustmentIn, dict(product_id=product_id, batch_id=batch_id, counted_qty=counted_qty,
                                      reason=reason))
    with UnitOfWork() as uow:
        product = stock_repo.lock_product(uow, dto.product_id)
        if product["tracks_batch"] and dto.batch_id is None:
            raise ValidationError(f"{product['name']} é controlado por lote: escolha o lote contado.")
        batch_id = dto.batch_id if product["tracks_batch"] else None
        if batch_id is not None:
            batch = stock_repo.lock_batch(uow, batch_id)
            if batch["product_id"] != product["id"]:
                raise ValidationError("O lote não pertence a este produto.")
            current = stock_repo.batch_balance(uow, batch_id)
        else:
            current = stock_repo.product_balance(uow, product["id"])
        counted = fmt.quantity(dto.counted_qty)
        diff = counted - current
        if diff == 0:
            raise BusinessRuleError("RN36", "A quantidade contada é igual ao saldo do sistema: nada a ajustar.")
        big_change = current == 0 or abs(diff) / current > Decimal("0.10")
        user = current_user()
        if big_change and (user is None or user.role not in ("admin", "manager")):
            raise PermissionDenied(
                "Ajuste acima de 10% do saldo exige perfil Gerente ou Administrador (RN36)."
            )
        movement_id = stock_core.add_movement(
            uow, product_id=product["id"], type="adjustment_in" if diff > 0 else "adjustment_out",
            quantity=diff, batch_id=batch_id, reason=f"Inventário: {dto.reason}",
        )
        audit.log(uow, "update", "stock_movement", movement_id,
                  {"kind": "adjustment", "product": product["name"], "batch_id": batch_id,
                   "system_qty": current, "counted_qty": counted, "difference": diff, "reason": dto.reason})
        return {"movement_id": movement_id, "difference": diff, "unit": product["unit"]}


# --------------------------------------------------------------------------- EST-05
def _discard_in(uow: UnitOfWork, product_id: int, batch_id: int | None, quantity, reason_code: str,
                notes: str | None) -> int:
    product = stock_repo.lock_product(uow, product_id)
    if product["tracks_batch"] and batch_id is None:
        raise ValidationError(f"{product['name']} é controlado por lote: escolha o lote a descartar.")
    text = label("discard.reason", reason_code) + (f": {notes}" if notes else "")
    movement_id = stock_core.add_movement(
        uow, product_id=product_id, type="discard", quantity=-fmt.quantity(quantity),
        batch_id=batch_id if product["tracks_batch"] else None, reason=f"Descarte — {text}",
    )
    audit.log(uow, "update", "stock_movement", movement_id,
              {"kind": "discard", "product": product["name"], "batch_id": batch_id,
               "quantity": fmt.quantity(quantity), "reason": text})
    return movement_id


@require_role(*ROLES_EDIT)
def discard(product_id: int, batch_id: int | None, quantity, reason_code: str, notes: str | None = None) -> int:
    """EST-05 — discard (expired, damaged, quality...). Also used for sour raw milk."""
    dto = validate(DiscardIn, dict(product_id=product_id, batch_id=batch_id, quantity=quantity,
                                   reason_code=reason_code, notes=notes))
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow, dto.product_id)
        return _discard_in(uow, dto.product_id, dto.batch_id, dto.quantity, dto.reason_code, dto.notes)


@require_role(*ROLES_EDIT)
def discard_expired(batch_ids: list[int], notes: str | None = None) -> int:
    """Discard the whole balance of the given expired batches in one transaction. Returns count."""
    if not batch_ids:
        raise ValidationError("Selecione ao menos um lote vencido.")
    count = 0
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow)
        today = fmt.today()
        for batch_id in sorted(set(batch_ids)):
            batch = stock_repo.lock_batch(uow, batch_id)
            if batch["expires_on"] >= today:
                raise BusinessRuleError("RN20", f"O lote {batch['code']} ainda está na validade.")
            balance = stock_repo.batch_balance(uow, batch_id)
            if balance <= 0:
                continue
            _discard_in(uow, batch["product_id"], batch_id, balance, "expired", notes)
            count += 1
    return count


# --------------------------------------------------------------------------- EST-06
@require_role(*ROLES_EDIT)
def internal_use(product_id: int, quantity, use_date: date, notes: str | None = None) -> int:
    """EST-06 — herd consumption of feed/medicines (cost feeds the own-milk cost in BI)."""
    dto = validate(InternalUseIn, dict(product_id=product_id, quantity=quantity, use_date=use_date, notes=notes))
    check_operation_date(dto.use_date)
    with UnitOfWork() as uow:
        product = stock_repo.lock_product(uow, dto.product_id)
        if product["category"] != "herd_input":
            raise ValidationError("Consumo interno é apenas para insumos do rebanho.")
        moved_at = fmt.now() if dto.use_date == fmt.today() else datetime.combine(dto.use_date, time(12), tzinfo=fmt.TZ)
        movement_id = stock_core.add_movement(
            uow, product_id=product["id"], type="internal_use", quantity=-fmt.quantity(dto.quantity),
            reason="Consumo do rebanho" + (f": {dto.notes}" if dto.notes else ""), moved_at=moved_at,
        )
        audit.log(uow, "update", "stock_movement", movement_id,
                  {"kind": "internal_use", "product": product["name"], "quantity": dto.quantity})
        return movement_id
