"""SQL for herd milking."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def animals_by_ids(uow: UnitOfWork, ids: list[int]) -> list[dict]:
    return uow.all("select id, tag, name, status, active from animal where id = any(:ids)", ids=ids)


def already_milked(uow: UnitOfWork, milking_date: date, shift: str, ids: list[int]) -> list[dict]:
    return uow.all(
        """select m.animal_id, a.tag from milking m join animal a on a.id = m.animal_id
           where m.milking_date = :d and m.shift = :s and m.status = 'active' and m.animal_id = any(:ids)""",
        d=milking_date, s=shift, ids=ids,
    )


def insert_milking(uow: UnitOfWork, data: dict) -> int:
    return uow.insert("milking", data)


def sheet(uow: UnitOfWork, milking_date: date, shift: str) -> list[dict]:
    return uow.all(
        """select a.id as animal_id, a.tag, a.name, a.breed,
                  (select round(avg(x.liters), 2) from milking x
                    where x.animal_id = a.id and x.status = 'active' and x.shift = :s
                      and x.milking_date between cast(:d as date) - 7 and cast(:d as date) - 1) as avg_7d,
                  m.liters as milked_liters
           from animal a
           left join milking m on m.animal_id = a.id and m.milking_date = :d and m.shift = :s
                              and m.status = 'active'
           where a.active and (a.status = 'lactating' or m.id is not null)
           order by a.tag""",
        d=milking_date, s=shift,
    )


def shift_receipts(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """select mr.id, mr.reference_date, mr.shift, mr.liters, mr.status, mr.received_at,
                  mr.rejection_reason, mr.cancel_reason, u.name as user_name,
                  (select count(*) from milking m where m.milk_receipt_id = mr.id) as animals
           from milk_receipt mr left join app_user u on u.id = mr.created_by
           where mr.source = 'own' and mr.reference_date between :a and :b
           order by mr.reference_date desc, mr.shift desc""",
        a=start, b=end,
    )


def list_milkings(uow: UnitOfWork, start: date, end: date, animal_id: int | None, shift: str | None) -> list[dict]:
    return uow.all(
        """select m.id, m.milking_date, m.shift, m.liters, m.status, m.milk_receipt_id,
                  a.id as animal_id, a.tag, a.name
           from milking m join animal a on a.id = m.animal_id
           where m.milking_date between :a and :b
             and (cast(:aid as bigint) is null or m.animal_id = :aid)
             and (cast(:s as text) is null or m.shift = :s)
           order by m.milking_date desc, m.shift, a.tag""",
        a=start, b=end, aid=animal_id, s=shift,
    )


def production_by_animal(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """select a.id as animal_id, a.tag, a.name, a.status,
                  coalesce(sum(m.liters), 0) as total_liters,
                  count(distinct m.milking_date) as days,
                  case when count(distinct m.milking_date) > 0
                       then round(sum(m.liters) / count(distinct m.milking_date), 2) else 0 end as avg_per_day
           from animal a
           join milking m on m.animal_id = a.id and m.status = 'active'
                         and m.milking_date between :a and :b
           group by a.id
           order by total_liters desc""",
        a=start, b=end,
    )


def daily_totals(uow: UnitOfWork, start: date, end: date) -> list[dict]:
    return uow.all(
        """select milking_date, sum(liters) as liters from milking
           where status = 'active' and milking_date between :a and :b
           group by milking_date order by milking_date""",
        a=start, b=end,
    )


def lock_receipt(uow: UnitOfWork, receipt_id: int) -> dict:
    return uow.one_or_404("select * from milk_receipt where id = :id for update",
                          "Entrada de leite não encontrada.", id=receipt_id)


def cancel_milkings(uow: UnitOfWork, receipt_id: int) -> None:
    uow.execute("update milking set status = 'canceled' where milk_receipt_id = :id", id=receipt_id)
