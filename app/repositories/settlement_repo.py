"""SQL for producer settlements (fechamento quinzenal)."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def open_receipts(uow: UnitOfWork, start: date, end: date, supplier_id: int | None, lock: bool = False) -> list[dict]:
    """Producer receipts not canceled and not yet settled in the period."""
    return uow.all(
        f"""select mr.id, mr.supplier_id, mr.reference_date, mr.received_at, mr.shift, mr.liters,
                   mr.fat_pct, mr.acidity_dornic, mr.status, mr.rejection_reason, mr.price_per_liter,
                   mr.total_amount
            from milk_receipt mr
            where mr.source = 'producer' and mr.status <> 'canceled' and mr.settlement_id is null
              and mr.reference_date between :a and :b
              and (cast(:sid as bigint) is null or mr.supplier_id = :sid)
            order by mr.supplier_id, mr.reference_date, mr.id
            {'for update' if lock else ''}""",
        a=start, b=end, sid=supplier_id,
    )


def producers(uow: UnitOfWork, ids: list[int]) -> list[dict]:
    return uow.all(
        "select id, name, city, pix_key, base_price_per_liter, document from supplier where id = any(:ids)",
        ids=ids,
    )


def overlapping(uow: UnitOfWork, supplier_id: int, start: date, end: date) -> dict | None:
    return uow.one(
        """select id, period_start, period_end from producer_settlement
           where supplier_id = :sid and status = 'confirmed'
             and period_start <= :b and period_end >= :a limit 1""",
        sid=supplier_id, a=start, b=end,
    )


def insert_settlement(uow: UnitOfWork, data: dict) -> int:
    return uow.insert("producer_settlement", data)


def link_receipts(uow: UnitOfWork, settlement_id: int, ids: list[int]) -> None:
    uow.execute("update milk_receipt set settlement_id = :s where id = any(:ids)", s=settlement_id, ids=ids)


def unlink_receipts(uow: UnitOfWork, settlement_id: int) -> None:
    uow.execute("update milk_receipt set settlement_id = null where settlement_id = :s", s=settlement_id)


def lock_settlement(uow: UnitOfWork, settlement_id: int) -> dict:
    return uow.one_or_404("select * from producer_settlement where id = :id for update",
                          "Fechamento não encontrado.", id=settlement_id)


def get_settlement(uow: UnitOfWork, settlement_id: int) -> dict:
    return uow.one_or_404(
        """select ps.*, s.name as supplier_name, s.city as supplier_city, s.pix_key, s.document as supplier_document,
                  ap.id as payable_id, ap.status as payable_status, ap.paid_on
           from producer_settlement ps
           join supplier s on s.id = ps.supplier_id
           left join account_payable ap on ap.settlement_id = ps.id
           where ps.id = :id""",
        "Fechamento não encontrado.", id=settlement_id,
    )


def settlement_receipts(uow: UnitOfWork, settlement_id: int) -> list[dict]:
    return uow.all(
        """select id, reference_date, received_at, shift, liters, fat_pct, acidity_dornic, status,
                  rejection_reason, price_per_liter, total_amount
           from milk_receipt where settlement_id = :id order by reference_date, id""",
        id=settlement_id,
    )


def payables(uow: UnitOfWork, settlement_id: int) -> list[dict]:
    return uow.all("select id, status from account_payable where settlement_id = :id", id=settlement_id)


def list_settlements(uow: UnitOfWork, start: date, end: date, supplier_id: int | None, status: str | None) -> list[dict]:
    return uow.all(
        """select ps.id, ps.supplier_id, s.name as supplier_name, ps.period_start, ps.period_end,
                  ps.approved_liters, ps.rejected_liters, ps.avg_fat_pct, ps.base_amount, ps.bonus_amount,
                  ps.total_amount, ps.due_date, ps.status, ps.created_at,
                  ap.status as payable_status, ap.paid_on
           from producer_settlement ps
           join supplier s on s.id = ps.supplier_id
           left join account_payable ap on ap.settlement_id = ps.id
           where ps.period_end >= :a and ps.period_start <= :b
             and (cast(:sid as bigint) is null or ps.supplier_id = :sid)
             and (cast(:st as text) is null or ps.status = :st)
           order by ps.period_end desc, s.name""",
        a=start, b=end, sid=supplier_id, st=status,
    )
