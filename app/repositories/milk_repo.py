"""SQL for milk receipts (third-party and own)."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def raw_milk_product_id(uow: UnitOfWork) -> int:
    return uow.one_or_404(
        "select id from product where category = 'raw_material' and active order by code = 'LC-001' desc, id limit 1",
        "Cadastre o produto 'Leite cru' (categoria matéria-prima).",
    )["id"]


def get_supplier(uow: UnitOfWork, supplier_id: int) -> dict:
    return uow.one_or_404("select * from supplier where id = :id", "Fornecedor não encontrado.", id=supplier_id)


def get_trip(uow: UnitOfWork, trip_id: int) -> dict:
    return uow.one_or_404(
        """select t.id, t.number, t.type, t.status, v.capacity_liters
           from trip t join vehicle v on v.id = t.vehicle_id where t.id = :id""",
        "Viagem não encontrada.", id=trip_id,
    )


def trip_liters(uow: UnitOfWork, trip_id: int) -> float:
    return uow.scalar(
        "select coalesce(sum(liters), 0) from milk_receipt where trip_id = :id and status <> 'canceled'", id=trip_id
    )


def open_collection_trips(uow: UnitOfWork) -> list[dict]:
    return uow.all(
        """select t.id, t.number, t.trip_date, r.name as route_name, v.capacity_liters,
                  t.number || ' · ' || r.name as name
           from trip t join route r on r.id = t.route_id join vehicle v on v.id = t.vehicle_id
           where t.type = 'collection' and t.status = 'in_transit'
           order by t.trip_date desc, t.id desc""",
    )


def insert_receipt(uow: UnitOfWork, data: dict) -> int:
    return uow.insert("milk_receipt", data)


def lock_receipt(uow: UnitOfWork, receipt_id: int) -> dict:
    return uow.one_or_404("select * from milk_receipt where id = :id for update",
                          "Entrada de leite não encontrada.", id=receipt_id)


def payables_of_receipt(uow: UnitOfWork, receipt_id: int) -> list[dict]:
    return uow.all("select id, status from account_payable where milk_receipt_id = :id", id=receipt_id)


def list_receipts(uow: UnitOfWork, start: date, end: date, source: str | None, supplier_id: int | None,
                  status: str | None, trip_id: int | None) -> list[dict]:
    return uow.all(
        """select mr.*, coalesce(s.name, 'Rebanho próprio') as supplier_name, t.number as trip_number,
                  u.name as user_name
           from milk_receipt mr
           left join supplier s on s.id = mr.supplier_id
           left join trip t on t.id = mr.trip_id
           left join app_user u on u.id = mr.created_by
           where mr.reference_date between :a and :b
             and (cast(:src as text) is null or mr.source = :src)
             and (cast(:sid as bigint) is null or mr.supplier_id = :sid)
             and (cast(:st as text) is null or mr.status = :st)
             and (cast(:tid as bigint) is null or mr.trip_id = :tid)
           order by mr.received_at desc, mr.id desc""",
        a=start, b=end, src=source, sid=supplier_id, st=status, tid=trip_id,
    )
