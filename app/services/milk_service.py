"""CMP-01..03 — receipt of milk from producers and suppliers (quality RN06/RN07, price RN09)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import milk_repo
from app.schemas.purchasing import MilkReceiptIn
from app.services import finance_core, stock_core

ROLES_EDIT = ("manager", "production")
ROLES_VIEW = ("manager", "production", "finance")


@dataclass
class QualityResult:
    status: str                 # approved | rejected
    reasons: list[str]          # rejection reasons
    warnings: list[str]         # non-blocking alerts

    @property
    def rejection_reason(self) -> str | None:
        return "; ".join(self.reasons) if self.reasons else None


def quality_limits(uow: UnitOfWork | None = None) -> dict:
    return {
        "acidity_min": settings.get_decimal("milk.acidity_min", "14", uow=uow),
        "acidity_max": settings.get_decimal("milk.acidity_max", "18", uow=uow),
        "temperature_max": settings.get_decimal("milk.temperature_max", "7", uow=uow),
    }


def classify_quality(antibiotic_test: str, acidity_dornic=None, temperature_c=None,
                     limits: dict | None = None) -> QualityResult:
    """Pure function (RN06/RN07). Also used by the page for the live preview."""
    limits = limits or quality_limits()
    reasons, warnings = [], []
    if antibiotic_test == "positive":
        reasons.append("Antibiótico positivo")
    elif antibiotic_test == "not_tested":
        warnings.append("Teste de antibiótico não realizado")
    if acidity_dornic is not None:
        acidity = fmt.to_decimal(acidity_dornic)
        if acidity < limits["acidity_min"] or acidity > limits["acidity_max"]:
            reasons.append(f"Acidez {fmt.num(acidity, 1)} °D fora da faixa "
                           f"{fmt.num(limits['acidity_min'], 0)}–{fmt.num(limits['acidity_max'], 0)} °D")
    else:
        warnings.append("Acidez não informada")
    if temperature_c is not None:
        temp = fmt.to_decimal(temperature_c)
        if temp > limits["temperature_max"]:
            reasons.append(f"Temperatura {fmt.num(temp, 1)} °C acima de {fmt.num(limits['temperature_max'], 0)} °C")
    else:
        warnings.append("Temperatura não informada")
    return QualityResult("rejected" if reasons else "approved", reasons, warnings)


@require_role(*ROLES_EDIT)
def register_receipt(data: dict) -> dict:
    """CMP-01 — register milk from a producer or a supplier.

    Returns ``{"milk_receipt_id", "status", "rejection_reason", "warnings", "total_amount", "price_per_liter"}``.
    """
    dto = validate(MilkReceiptIn, data)
    received_at = dto.received_at or fmt.now()
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=fmt.TZ)
    reference_date = received_at.astimezone(fmt.TZ).date()
    check_operation_date(reference_date, label="Data do recebimento")

    with UnitOfWork() as uow:
        supplier = milk_repo.get_supplier(uow, dto.supplier_id)
        expected_type = "milk_producer" if dto.source == "producer" else "milk_supplier"
        if not supplier["active"]:
            raise BusinessRuleError("RN04", f"{supplier['name']} está inativo.")
        if supplier["type"] != expected_type:
            raise ValidationError("O cadastro escolhido não é um "
                                  + ("produtor de leite." if dto.source == "producer" else "fornecedor de leite."))

        warnings: list[str] = []
        if dto.trip_id is not None:
            trip = milk_repo.get_trip(uow, dto.trip_id)
            if trip["type"] != "collection" or trip["status"] != "in_transit":
                raise BusinessRuleError("RN29", "A viagem informada não é uma coleta em rota.")
            loaded = milk_repo.trip_liters(uow, dto.trip_id) + dto.liters
            if trip["capacity_liters"] and loaded > trip["capacity_liters"]:
                warnings.append(f"Carga da viagem {trip['number']} ({fmt.num(loaded, 0)} L) passa da capacidade "
                                f"do tanque ({fmt.num(trip['capacity_liters'], 0)} L).")

        quality = classify_quality(dto.antibiotic_test, dto.acidity_dornic, dto.temperature_c, quality_limits(uow))
        warnings = quality.warnings + warnings

        if dto.source == "producer":
            price = fmt.to_decimal(supplier["base_price_per_liter"], 4)
        else:
            if dto.price_per_liter is None or dto.price_per_liter <= 0:
                raise ValidationError("Informe o preço por litro do fornecedor.")
            price = fmt.to_decimal(dto.price_per_liter, 4)

        approved = quality.status == "approved"
        liters = fmt.to_decimal(dto.liters, 2)
        total = fmt.money(liters * price) if approved else Decimal("0")
        receipt_id = milk_repo.insert_receipt(uow, {
            "received_at": received_at,
            "reference_date": reference_date,
            "shift": dto.shift,
            "source": dto.source,
            "supplier_id": dto.supplier_id,
            "trip_id": dto.trip_id,
            "liters": liters,
            "temperature_c": dto.temperature_c,
            "acidity_dornic": dto.acidity_dornic,
            "fat_pct": dto.fat_pct,
            "antibiotic_test": dto.antibiotic_test,
            "status": quality.status,
            "rejection_reason": quality.rejection_reason,
            "price_per_liter": price,
            "total_amount": total,
            "invoice_number": dto.invoice_number,
            "created_by": current_user_id(),
        })

        if approved:
            stock_core.add_movement(
                uow,
                product_id=milk_repo.raw_milk_product_id(uow),
                type="milk_receipt",
                quantity=liters,
                unit_cost=price,
                update_average_cost=True,
                moved_at=received_at,
                milk_receipt_id=receipt_id,
            )
            if dto.source == "supplier" and total > 0:
                finance_core.create_payable(
                    uow,
                    description=f"Leite de {supplier['name']} ({fmt.num(liters, 0)} L em {fmt.date_br(reference_date)})",
                    amount=total,
                    due_date=reference_date + timedelta(days=supplier["payment_term_days"] or 0),
                    source="milk_receipt",
                    category_code="MILK_SUPPLIER",
                    supplier_id=dto.supplier_id,
                    issue_date=reference_date,
                    milk_receipt_id=receipt_id,
                )
        audit.log(uow, "create", "milk_receipt", receipt_id,
                  {"source": dto.source, "supplier": supplier["name"], "liters": liters, "status": quality.status})

    return {
        "milk_receipt_id": receipt_id,
        "status": quality.status,
        "rejection_reason": quality.rejection_reason,
        "warnings": warnings,
        "total_amount": total,
        "price_per_liter": price,
    }


@require_role(*ROLES_EDIT)
def cancel_receipt(milk_receipt_id: int, reason: str) -> None:
    """CMP-02 — cancel a third-party receipt (RN11, RN19, RN03)."""
    if not reason or not reason.strip():
        raise ValidationError("Informe o motivo do cancelamento.")
    reason = reason.strip()
    with UnitOfWork() as uow:
        receipt = milk_repo.lock_receipt(uow, milk_receipt_id)
        if receipt["status"] == "canceled":
            raise BusinessRuleError("RN03", "Esta entrada já está cancelada.")
        if receipt["source"] == "own":
            raise BusinessRuleError("RN03", "Entradas do rebanho próprio são canceladas pela tela de Ordenha.")
        if receipt["settlement_id"] is not None:
            raise BusinessRuleError("RN11", "Esta entrada já faz parte de um fechamento de produtor. "
                                            "Cancele o fechamento antes.")
        if receipt["status"] == "approved":
            try:
                stock_core.reverse_origin(uow, "milk_receipt_id", milk_receipt_id, reason, update_average_cost=True)
            except BusinessRuleError as exc:
                raise BusinessRuleError(
                    "RN19", "Não é possível cancelar: o leite já foi usado na produção. " + exc.message
                ) from None
        for ap in milk_repo.payables_of_receipt(uow, milk_receipt_id):
            if ap["status"] == "paid":
                raise BusinessRuleError("RN32", "A conta a pagar desta entrada já foi paga. "
                                                "Estorne o pagamento no Financeiro antes de cancelar.")
            finance_core.cancel_title(uow, "payable", ap["id"], f"Entrada de leite cancelada: {reason}")
        uow.update("milk_receipt", milk_receipt_id, {
            "status": "canceled", "canceled_at": fmt.now(), "canceled_by": current_user_id(),
            "cancel_reason": reason,
        })
        audit.log(uow, "cancel", "milk_receipt", milk_receipt_id, {"reason": reason})


@require_role(*ROLES_VIEW)
def list_receipts(start: date, end: date, source: str | None = None, supplier_id: int | None = None,
                  status: str | None = None, trip_id: int | None = None) -> dict:
    """CMP-03 — receipts in the period with totals."""
    with read() as uow:
        rows = milk_repo.list_receipts(uow, start, end, source, supplier_id, status, trip_id)
    valid = [r for r in rows if r["status"] != "canceled"]
    approved = sum((r["liters"] for r in valid if r["status"] == "approved"), Decimal("0"))
    rejected = sum((r["liters"] for r in valid if r["status"] == "rejected"), Decimal("0"))
    total_liters = approved + rejected
    return {
        "rows": rows,
        "approved_liters": approved,
        "rejected_liters": rejected,
        "rejected_pct": (rejected / total_liters * 100) if total_liters else Decimal("0"),
        "amount": sum((r["total_amount"] for r in valid), Decimal("0")),
        "own_liters": sum((r["liters"] for r in valid if r["source"] == "own" and r["status"] == "approved"),
                          Decimal("0")),
    }


@require_role(*ROLES_VIEW)
def open_collection_trips() -> list[dict]:
    """Collection trips currently in transit (for the receipt form)."""
    with read() as uow:
        return milk_repo.open_collection_trips(uow)


@require_role(*ROLES_VIEW)
def current_quality_limits() -> dict:
    return quality_limits()
