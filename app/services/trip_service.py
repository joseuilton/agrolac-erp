"""LOG-01..07 — collection and delivery trips."""

from __future__ import annotations

from datetime import date

from app.core import audit, fmt
from app.core.auth import current_user_id, has_role, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, PermissionDenied, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import base_repo, sales_repo, trip_repo
from app.schemas.sales import CompleteTripIn, TripIn
from app.services import finance_core

ROLES = ("manager", "production", "sales")


def _check_type_role(trip_type: str) -> None:
    """production handles collection trips; sales handles delivery trips; manager/admin both."""
    if has_role("manager"):
        return
    if trip_type == "collection" and not has_role("production"):
        raise PermissionDenied("Viagens de coleta são do perfil Produção.")
    if trip_type == "delivery" and not has_role("sales"):
        raise PermissionDenied("Viagens de entrega são do perfil Vendas.")


def _lock(uow: UnitOfWork, trip_id: int, expected_status: tuple[str, ...] | None = None) -> dict:
    trip = trip_repo.lock_trip(uow, trip_id)
    _check_type_role(trip["type"])
    if expected_status and trip["status"] not in expected_status:
        raise BusinessRuleError("RN29", "Esta ação não é permitida no status atual da viagem.")
    return trip


# --------------------------------------------------------------------------- LOG-01
@require_role(*ROLES)
def create_trip(type: str, trip_date: date, route_id: int, vehicle_id: int, driver_id: int,
                start_km=None) -> dict:
    dto = validate(TripIn, dict(type=type, trip_date=trip_date, route_id=route_id, vehicle_id=vehicle_id,
                                driver_id=driver_id, start_km=start_km))
    _check_type_role(dto.type)
    check_operation_date(dto.trip_date, allow_future_days=30, label="Data da viagem")
    with UnitOfWork() as uow:
        route = base_repo.get(uow, "route", dto.route_id)
        if not route["active"] or route["type"] != dto.type:
            raise ValidationError("Escolha uma rota ativa do mesmo tipo da viagem.")
        vehicle = base_repo.get(uow, "vehicle", dto.vehicle_id)
        if not vehicle["active"] or vehicle["usage_type"] not in (dto.type, "mixed"):
            raise ValidationError("Veículo inativo ou incompatível com o tipo da viagem.")
        driver = base_repo.get(uow, "driver", dto.driver_id)
        if not driver["active"]:
            raise ValidationError("Motorista inativo.")
        busy = trip_repo.busy_resources(uow, dto.trip_date, dto.vehicle_id, dto.driver_id)
        if busy:
            what = []
            for b in busy:
                if b["vehicle_id"] == dto.vehicle_id:
                    what.append(f"veículo na viagem {b['number']}")
                if b["driver_id"] == dto.driver_id:
                    what.append(f"motorista na viagem {b['number']}")
            raise BusinessRuleError("RN29", "Recurso já alocado nesta data: " + "; ".join(what) + ".")
        number = uow.next_number("VG")
        trip_id = uow.insert("trip", {
            "number": number, "type": dto.type, "trip_date": dto.trip_date, "route_id": dto.route_id,
            "vehicle_id": dto.vehicle_id, "driver_id": dto.driver_id, "status": "planned",
            "start_km": dto.start_km, "created_at": fmt.now(), "created_by": current_user_id(),
        })
        audit.log(uow, "create", "trip", trip_id, {"number": number, "type": dto.type})
    return {"id": trip_id, "number": number}


# --------------------------------------------------------------------------- LOG-02
@require_role("manager", "sales")
def add_sales(trip_id: int, sale_ids: list[int]) -> dict:
    if not sale_ids:
        raise ValidationError("Selecione ao menos um pedido.")
    with UnitOfWork() as uow:
        trip = _lock(uow, trip_id, ("planned",))
        if trip["type"] != "delivery":
            raise BusinessRuleError("RN29", "Só viagens de entrega recebem pedidos.")
        vehicle = base_repo.get(uow, "vehicle", trip["vehicle_id"])
        load = trip_repo.load_weight(uow, trip_id)
        for sale_id in sorted(set(sale_ids)):
            sale = sales_repo.lock_sale(uow, sale_id)
            if not (sale["channel"] == "wholesale" and sale["status"] == "invoiced"
                    and sale["delivery_status"] == "pending" and sale["trip_id"] is None):
                raise BusinessRuleError(
                    "RN29", f"{sale['number']}: só entram pedidos de atacado faturados aguardando entrega.")
            load += trip_repo.sale_weight(uow, sale_id)
            uow.update("sale", sale_id, {"trip_id": trip_id})
        capacity = vehicle["capacity_kg"]
        if capacity and load > capacity:
            raise BusinessRuleError(
                "RN29", f"Carga de {fmt.num(load, 1)} kg excede a capacidade do veículo ({fmt.num(capacity, 1)} kg).")
        audit.log(uow, "update", "trip", trip_id, {"added_sales": sale_ids, "load_kg": load})
    return {"load_kg": load, "capacity_kg": capacity}


@require_role("manager", "sales")
def remove_sale(trip_id: int, sale_id: int) -> None:
    with UnitOfWork() as uow:
        _lock(uow, trip_id, ("planned",))
        sale = sales_repo.lock_sale(uow, sale_id)
        if sale["trip_id"] != trip_id:
            raise ValidationError("O pedido não está nesta viagem.")
        uow.update("sale", sale_id, {"trip_id": None})
        audit.log(uow, "update", "trip", trip_id, {"removed_sale": sale["number"]})


@require_role(*ROLES)
def pending_deliveries(route_id: int | None = None) -> list[dict]:
    with read() as uow:
        return trip_repo.pending_deliveries(uow, route_id)


# --------------------------------------------------------------------------- LOG-03
@require_role(*ROLES)
def start_trip(trip_id: int, start_km) -> None:
    if start_km is None or fmt.to_decimal(start_km) < 0:
        raise ValidationError("Informe o km inicial.")
    with UnitOfWork() as uow:
        trip = _lock(uow, trip_id, ("planned",))
        sales = trip_repo.trip_sales(uow, trip_id)
        if trip["type"] == "delivery" and not sales:
            raise BusinessRuleError("RN29", "Adicione ao menos um pedido antes de iniciar a entrega.")
        uow.update("trip", trip_id, {"status": "in_transit", "start_km": fmt.to_decimal(start_km, 1),
                                     "departed_at": fmt.now()})
        for s in sales:
            if s.get("delivery_status", "pending") == "pending":  # keep returned/delivered as they are
                uow.update("sale", s["id"], {"delivery_status": "in_transit"})
        audit.log(uow, "start", "trip", trip_id, {"number": trip["number"]})


# --------------------------------------------------------------------------- LOG-04
@require_role("manager", "sales")
def confirm_delivery(sale_id: int) -> None:
    with UnitOfWork() as uow:
        sale = sales_repo.lock_sale(uow, sale_id)
        if sale["delivery_status"] != "in_transit":
            raise BusinessRuleError("RN29", "Só é possível confirmar entregas de pedidos em rota.")
        uow.update("sale", sale_id, {"delivery_status": "delivered", "delivered_at": fmt.now()})
        audit.log(uow, "deliver", "sale", sale_id, {"number": sale["number"]})


# --------------------------------------------------------------------------- LOG-05
@require_role(*ROLES)
def complete_trip(trip_id: int, end_km, fuel_cost=0, other_expenses=0, notes: str | None = None) -> dict:
    dto = validate(CompleteTripIn, dict(end_km=end_km, fuel_cost=fuel_cost, other_expenses=other_expenses,
                                        notes=notes))
    with UnitOfWork() as uow:
        trip = _lock(uow, trip_id, ("in_transit",))
        if trip["start_km"] is not None and dto.end_km < trip["start_km"]:
            raise ValidationError(f"Km final deve ser maior ou igual ao inicial ({fmt.num(trip['start_km'], 1)}).")
        summary: dict = {}
        if trip["type"] == "delivery":
            sales = trip_repo.trip_sales(uow, trip_id)
            pending = [s["number"] for s in sales if s["delivery_status"] not in ("delivered", "returned")]
            if pending:
                raise BusinessRuleError(
                    "RN29", "Resolva as entregas pendentes antes de concluir: " + ", ".join(pending) + ".")
            summary = {"delivered": sum(1 for s in sales if s["delivery_status"] == "delivered"),
                       "returned": sum(1 for s in sales if s["delivery_status"] == "returned")}
        else:
            receipts = trip_repo.trip_milk_receipts(uow, trip_id)
            summary = {"liters": sum((r["liters"] for r in receipts if r["status"] == "approved"), 0),
                       "rejected": sum((r["liters"] for r in receipts if r["status"] == "rejected"), 0)}
        expenses = fmt.money(dto.fuel_cost) + fmt.money(dto.other_expenses)
        if expenses > 0:
            finance_core.create_payable(
                uow, description=f"Viagem {trip['number']}: combustível e despesas", amount=expenses,
                due_date=fmt.today(), source="trip", category_code="FREIGHT", trip_id=trip_id,
            )
        uow.update("trip", trip_id, {
            "status": "completed", "end_km": fmt.to_decimal(dto.end_km, 1), "fuel_cost": fmt.money(dto.fuel_cost),
            "other_expenses": fmt.money(dto.other_expenses), "notes": dto.notes, "returned_at": fmt.now(),
        })
        km = (dto.end_km - trip["start_km"]) if trip["start_km"] is not None else None
        summary.update({"km": km, "expenses": expenses})
        audit.log(uow, "complete", "trip", trip_id, {"number": trip["number"], **summary})
    return summary


# --------------------------------------------------------------------------- LOG-06
@require_role(*ROLES)
def cancel_trip(trip_id: int, reason: str) -> None:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Informe o motivo do cancelamento.")
    with UnitOfWork() as uow:
        trip = _lock(uow, trip_id, ("planned",))
        uow.execute("update sale set trip_id = null where trip_id = :id", id=trip_id)
        if trip["type"] == "collection":
            uow.execute("update milk_receipt set trip_id = null where trip_id = :id", id=trip_id)
        uow.update("trip", trip_id, {"status": "canceled", "canceled_at": fmt.now(),
                                     "canceled_by": current_user_id(), "cancel_reason": reason})
        audit.log(uow, "cancel", "trip", trip_id, {"number": trip["number"], "reason": reason})


# --------------------------------------------------------------------------- LOG-07
@require_role(*ROLES)
def list_trips(start: date | None = None, end: date | None = None, type_: str | None = None,
               statuses: list[str] | None = None) -> list[dict]:
    with read() as uow:
        return trip_repo.list_trips(uow, start, end, type_, statuses)


@require_role(*ROLES)
def get_trip(trip_id: int) -> dict:
    with read() as uow:
        trip = trip_repo.get_trip(uow, trip_id)
        if trip["type"] == "delivery":
            trip["sales"] = trip_repo.trip_sales(uow, trip_id)
            trip["load_kg"] = sum((s["weight_kg"] for s in trip["sales"]), 0)
            trip["milk_receipts"] = []
        else:
            trip["sales"] = []
            trip["milk_receipts"] = trip_repo.trip_milk_receipts(uow, trip_id)
            trip["load_liters"] = sum((r["liters"] for r in trip["milk_receipts"]), 0)
        return trip
