"""SQL for purchases of inputs."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def products_by_ids(uow: UnitOfWork, ids: list[int]) -> list[dict]:
    return uow.all("select id, name, unit, category, active from product where id = any(:ids)", ids=ids)


def get_supplier(uow: UnitOfWork, supplier_id: int) -> dict:
    return uow.one_or_404("select * from supplier where id = :id", "Fornecedor não encontrado.", id=supplier_id)


def lock_purchase(uow: UnitOfWork, purchase_id: int) -> dict:
    return uow.one_or_404("select * from purchase where id = :id for update",
                          "Compra não encontrada.", id=purchase_id)


def get_purchase(uow: UnitOfWork, purchase_id: int) -> dict:
    return uow.one_or_404(
        """select p.*, s.name as supplier_name, fa.name as account_name
           from purchase p join supplier s on s.id = p.supplier_id
           left join financial_account fa on fa.id = p.financial_account_id
           where p.id = :id""",
        "Compra não encontrada.", id=purchase_id,
    )


def items(uow: UnitOfWork, purchase_id: int) -> list[dict]:
    return uow.all(
        """select pi.*, p.name as product_name, p.unit, p.category
           from purchase_item pi join product p on p.id = pi.product_id
           where pi.purchase_id = :id order by pi.product_id""",
        id=purchase_id,
    )


def delete_items(uow: UnitOfWork, purchase_id: int) -> None:
    uow.execute("delete from purchase_item where purchase_id = :id", id=purchase_id)


def insert_item(uow: UnitOfWork, data: dict) -> int:
    return uow.insert("purchase_item", data)


def update_item(uow: UnitOfWork, item_id: int, quantity, unit_cost, subtotal) -> None:
    uow.execute(
        "update purchase_item set quantity = :q, unit_cost = :c, subtotal = :s where id = :id",
        q=quantity, c=unit_cost, s=subtotal, id=item_id,
    )


def payables(uow: UnitOfWork, purchase_id: int) -> list[dict]:
    return uow.all(
        """select id, installment, total_installments, amount, due_date, status, paid_on, description
           from account_payable where purchase_id = :id order by installment, id""",
        id=purchase_id,
    )


def list_purchases(uow: UnitOfWork, start: date, end: date, supplier_id: int | None, status: str | None) -> list[dict]:
    return uow.all(
        """select p.id, p.number, p.order_date, p.expected_date, p.received_date, p.status, p.payment_terms,
                  p.installments, p.total_amount, p.invoice_number, s.name as supplier_name,
                  (select count(*) from purchase_item pi where pi.purchase_id = p.id) as items_count
           from purchase p join supplier s on s.id = p.supplier_id
           where p.order_date between :a and :b
             and (cast(:sid as bigint) is null or p.supplier_id = :sid)
             and (cast(:st as text) is null or p.status = :st)
           order by p.order_date desc, p.id desc""",
        a=start, b=end, sid=supplier_id, st=status,
    )


def below_min(uow: UnitOfWork) -> list[dict]:
    return uow.all(
        """select product_id as id, name, unit, category, balance, min_stock, average_cost,
                  greatest(min_stock * 2 - balance, min_stock) as suggested_qty
           from v_product_stock
           where active and category in ('production_input', 'herd_input') and balance < min_stock
           order by name""",
    )
