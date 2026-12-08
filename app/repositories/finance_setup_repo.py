"""SQL for financial categories and financial accounts (setup)."""

from __future__ import annotations

from app.core.db import UnitOfWork

CATEGORY_REFERENCES = [
    ("account_payable", "category_id"),
    ("account_receivable", "category_id"),
    ("financial_entry", "category_id"),
]
ACCOUNT_REFERENCES = [
    ("financial_entry", "financial_account_id"),
    ("account_payable", "financial_account_id"),
    ("account_receivable", "financial_account_id"),
    ("sale", "financial_account_id"),
    ("purchase", "financial_account_id"),
]


def list_categories(uow: UnitOfWork, type_: str | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select fc.*,
                  (select count(*) from account_payable ap where ap.category_id = fc.id)
                + (select count(*) from account_receivable ar where ar.category_id = fc.id) as titles_count
           from financial_category fc
           where (cast(:t as text) is null or fc.type = :t)
             and (cast(:act as boolean) is null or fc.active = :act)
           order by fc.type desc, fc.group_name, fc.name""",
        t=type_,
        act=active,
    )


def category_in_use(uow: UnitOfWork, category_id: int) -> bool:
    return bool(uow.scalar(
        """select 1 where exists (select 1 from account_payable where category_id = :id)
              or exists (select 1 from account_receivable where category_id = :id)
              or exists (select 1 from financial_entry where category_id = :id)""",
        id=category_id,
    ))


def list_accounts(uow: UnitOfWork, active: bool | None) -> list[dict]:
    return uow.all(
        """select fa.*, b.balance,
                  (select count(*) from financial_entry fe where fe.financial_account_id = fa.id) as entries_count
           from financial_account fa
           join v_financial_account_balance b on b.financial_account_id = fa.id
           where (cast(:act as boolean) is null or fa.active = :act)
           order by fa.type, fa.name""",
        act=active,
    )


def account_has_entries(uow: UnitOfWork, account_id: int) -> bool:
    return bool(uow.scalar("select 1 from financial_entry where financial_account_id = :id limit 1", id=account_id))
