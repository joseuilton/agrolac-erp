"""SQL for animals (herd)."""

from __future__ import annotations

from app.core.db import UnitOfWork

REFERENCES = [("milking", "animal_id")]


def list_animals(uow: UnitOfWork, search: str | None, status: str | None, active: bool | None,
                 today) -> list[dict]:
    return uow.all(
        """select a.*,
                  coalesce((select sum(m.liters) / 7.0 from milking m
                            where m.animal_id = a.id and m.status = 'active'
                              and m.milking_date > cast(:today as date) - 7), 0) as avg_liters_7d
           from animal a
           where (cast(:q as text) is null or a.tag ilike :q or a.name ilike :q or a.breed ilike :q)
             and (cast(:s as text) is null or a.status = :s)
             and (cast(:act as boolean) is null or a.active = :act)
           order by a.tag""",
        q=f"%{search}%" if search else None,
        s=status,
        act=active,
        today=today,
    )


def milk_by_day(uow: UnitOfWork, animal_id: int, days: int, today) -> list[dict]:
    return uow.all(
        """select d::date as day,
                  coalesce(sum(m.liters) filter (where m.shift = 'morning'), 0) as morning,
                  coalesce(sum(m.liters) filter (where m.shift = 'afternoon'), 0) as afternoon,
                  coalesce(sum(m.liters), 0) as total
           from generate_series(cast(:today as date) - (cast(:days as int) - 1), cast(:today as date), interval '1 day') d
           left join milking m on m.milking_date = d::date and m.animal_id = :id and m.status = 'active'
           group by d order by d""",
        id=animal_id,
        days=days,
        today=today,
    )
