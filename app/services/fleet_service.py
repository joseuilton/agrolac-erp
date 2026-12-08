"""CAD-VEI / CAD-MOT / CAD-ROT — vehicles, drivers and routes."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import normalize_cpf, normalize_plate, validate
from app.repositories import base_repo, fleet_repo
from app.schemas.master_data import DriverIn, RouteIn, VehicleIn
from app.services import crud, lookup_service

ROLES_EDIT = ("manager",)
ROLES_VIEW = ("manager", "production", "sales", "finance")


# ------------------------------------------------------------------ vehicles
@require_role(*ROLES_VIEW)
def list_vehicles(active: bool | None = True) -> list[dict]:
    with read() as uow:
        return fleet_repo.list_vehicles(uow, active)


def _vehicle_values(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(VehicleIn, data)
    values = dto.model_dump()
    values["plate"] = normalize_plate(dto.plate)
    if base_repo.exists_other(uow, "vehicle", "plate", values["plate"], exclude_id):
        raise ValidationError("Já existe um veículo com esta placa.", {"plate": "duplicada"})
    if dto.usage_type in ("collection", "mixed") and not dto.capacity_liters:
        raise ValidationError("Veículos de coleta exigem a capacidade em litros.")
    if dto.usage_type in ("delivery", "mixed") and not dto.capacity_kg:
        raise ValidationError("Veículos de entrega exigem a capacidade em kg.")
    if dto.usage_type == "collection":
        values["capacity_kg"] = None
    if dto.usage_type == "delivery":
        values["capacity_liters"] = None
    return values


@require_role(*ROLES_EDIT)
def create_vehicle(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _vehicle_values(uow, data, None)
        values["created_by"] = current_user_id()
        vid = uow.insert("vehicle", values)
        audit.log(uow, "create", "vehicle", vid, {"plate": values["plate"]})
    lookup_service.invalidate()
    return vid


@require_role(*ROLES_EDIT)
def update_vehicle(vehicle_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "vehicle", vehicle_id, lock=True)
        values = _vehicle_values(uow, data, vehicle_id)
        base_repo.update_stamped(uow, "vehicle", vehicle_id, values, current_user_id())
        audit.log(uow, "update", "vehicle", vehicle_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES_EDIT)
def remove_vehicle(vehicle_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "vehicle", vehicle_id, fleet_repo.VEHICLE_REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_vehicle(vehicle_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "vehicle", vehicle_id)
    lookup_service.invalidate()


# ------------------------------------------------------------------ drivers
@require_role(*ROLES_VIEW)
def list_drivers(active: bool | None = True) -> list[dict]:
    with read() as uow:
        return fleet_repo.list_drivers(uow, active)


def _driver_values(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(DriverIn, data)
    values = dto.model_dump()
    values["tax_id"] = normalize_cpf(dto.tax_id)
    if base_repo.exists_other(uow, "driver", "tax_id", values["tax_id"], exclude_id):
        raise ValidationError("Já existe um motorista com este CPF.", {"tax_id": "duplicado"})
    return values


@require_role(*ROLES_EDIT)
def create_driver(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _driver_values(uow, data, None)
        values["created_by"] = current_user_id()
        did = uow.insert("driver", values)
        audit.log(uow, "create", "driver", did, {"name": values["name"]})
    lookup_service.invalidate()
    return did


@require_role(*ROLES_EDIT)
def update_driver(driver_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "driver", driver_id, lock=True)
        values = _driver_values(uow, data, driver_id)
        base_repo.update_stamped(uow, "driver", driver_id, values, current_user_id())
        audit.log(uow, "update", "driver", driver_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES_EDIT)
def remove_driver(driver_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "driver", driver_id, fleet_repo.DRIVER_REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_driver(driver_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "driver", driver_id)
    lookup_service.invalidate()


# ------------------------------------------------------------------ routes
@require_role(*ROLES_VIEW)
def list_routes(type_: str | None = None, active: bool | None = True) -> list[dict]:
    with read() as uow:
        return fleet_repo.list_routes(uow, type_, active)


def _route_values(uow: UnitOfWork, data: dict, exclude_id: int | None) -> dict:
    dto = validate(RouteIn, data)
    if base_repo.exists_other(uow, "route", "name", dto.name, exclude_id):
        raise ValidationError("Já existe uma rota com este nome.", {"name": "duplicado"})
    return dto.model_dump()


@require_role(*ROLES_EDIT)
def create_route(data: dict) -> int:
    with UnitOfWork() as uow:
        values = _route_values(uow, data, None)
        values["created_by"] = current_user_id()
        rid = uow.insert("route", values)
        audit.log(uow, "create", "route", rid, {"name": values["name"]})
    lookup_service.invalidate()
    return rid


@require_role(*ROLES_EDIT)
def update_route(route_id: int, data: dict) -> None:
    with UnitOfWork() as uow:
        before = base_repo.get(uow, "route", route_id, lock=True)
        values = _route_values(uow, data, route_id)
        if values["type"] != before["type"] and fleet_repo.route_in_use(uow, route_id):
            raise BusinessRuleError("RN04", "O tipo da rota não pode mudar: ela já tem viagens ou clientes/produtores.")
        base_repo.update_stamped(uow, "route", route_id, values, current_user_id())
        audit.log(uow, "update", "route", route_id, crud.changed_fields(before, values))
    lookup_service.invalidate()


@require_role(*ROLES_EDIT)
def remove_route(route_id: int) -> str:
    with UnitOfWork() as uow:
        result = crud.remove(uow, "route", route_id, fleet_repo.ROUTE_REFERENCES)
    lookup_service.invalidate()
    return result


@require_role(*ROLES_EDIT)
def reactivate_route(route_id: int) -> None:
    with UnitOfWork() as uow:
        crud.reactivate(uow, "route", route_id)
    lookup_service.invalidate()
