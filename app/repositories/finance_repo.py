"""SQL for payables, receivables, financial entries and accounts."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.db import UnitOfWork


def category_by_code(uow: UnitOfWork, code: str) -> dict:
    return uow.one_or_404(
        "select id, name, type from financial_category where code = :c",
        f"Categoria financeira de sistema '{code}' não encontrada. Rode os seeds.",
        c=code,
    )


def get_category(uow: UnitOfWork, category_id: int) -> dict:
    return uow.one_or_404(
        "select id, name, type, active from financial_category where id = :id",
        "Categoria financeira não encontrada.",
        id=category_id,
    )


def lock_account(uow: UnitOfWork, account_id: int) -> dict:
    return uow.one_or_404(
        """select id, name, type, active, allow_negative_balance, opening_balance
           from financial_account where id = :id for update""",
        "Conta financeira não encontrada.",
        id=account_id,
    )


def account_balance(uow: UnitOfWork, account_id: int) -> Decimal:
    return uow.scalar(
        """select fa.opening_balance + coalesce(sum(case when fe.type = 'inflow' then fe.amount
                                                         else -fe.amount end), 0)
           from financial_account fa
           left join financial_entry fe on fe.financial_account_id = fa.id
           where fa.id = :id group by fa.id""",
        id=account_id,
    )


def first_account_of_type(uow: UnitOfWork, type_: str) -> int | None:
    return uow.scalar(
        "select id from financial_account where type = :t and active order by id limit 1", t=type_
    )


def insert_payable(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("account_payable", data)


def insert_receivable(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("account_receivable", data)


def insert_entry(uow: UnitOfWork, data: dict[str, Any]) -> int:
    return uow.insert("financial_entry", data)


def lock_payable(uow: UnitOfWork, payable_id: int) -> dict:
    return uow.one_or_404(
        "select * from account_payable where id = :id for update",
        "Conta a pagar não encontrada.",
        id=payable_id,
    )


def lock_receivable(uow: UnitOfWork, receivable_id: int) -> dict:
    return uow.one_or_404(
        "select * from account_receivable where id = :id for update",
        "Conta a receber não encontrada.",
        id=receivable_id,
    )


def entries_of(uow: UnitOfWork, column: str, value: int) -> list[dict]:
    """Entries of a payable/receivable that were not reversed yet."""
    if column not in ("account_payable_id", "account_receivable_id", "sale_return_id"):
        raise ValueError(column)
    return uow.all(
        f"""select * from financial_entry e
            where e.{column} = :v and e.source <> 'reversal'
              and not exists (select 1 from financial_entry r where r.reversed_entry_id = e.id)
            order by e.id""",
        v=value,
    )


def get_entry(uow: UnitOfWork, entry_id: int) -> dict:
    return uow.one_or_404("select * from financial_entry where id = :id", "Lançamento não encontrado.", id=entry_id)
