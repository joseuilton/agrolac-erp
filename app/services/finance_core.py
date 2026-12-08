"""Shared financial operations used by purchases, sales, logistics and finance.

* ``create_payable`` / ``create_receivable`` (with ``split_installments``)
* ``post_entry``          — moves money in a financial account (RN34)
* ``settle_payable`` / ``settle_receivable`` — pay/receive a title (RN32)
* ``reverse_settlement``  — undo a payment/receipt
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from app.core import fmt
from app.core.auth import current_user_id
from app.core.db import UnitOfWork
from app.core.errors import BusinessRuleError, ValidationError
from app.repositories import finance_repo

ZERO = Decimal("0")


def split_installments(total, count: int) -> list[Decimal]:
    """Split ``total`` in ``count`` parts; the cents difference goes to the last one."""
    total = fmt.money(total)
    count = max(int(count), 1)
    if total < Decimal("0.01") * count:
        raise ValidationError(f"Valor {fmt.brl(total)} pequeno demais para {count} parcelas (mínimo R$ 0,01 cada).")
    # floor to the cent so every part is >= 0.01 and the remainder goes to the last one
    part = (total / count).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    parts = [part] * count
    parts[-1] = total - part * (count - 1)
    return parts


def installment_dates(first_due: date, count: int, interval_days: int = 30) -> list[date]:
    return [first_due + timedelta(days=interval_days * i) for i in range(max(count, 1))]


def category_id(uow: UnitOfWork, code: str) -> int:
    return finance_repo.category_by_code(uow, code)["id"]


def create_payable(
    uow: UnitOfWork,
    *,
    description: str,
    amount,
    due_date: date,
    source: str,
    category_code: str | None = None,
    category_id_: int | None = None,
    supplier_id: int | None = None,
    issue_date: date | None = None,
    installment: int = 1,
    total_installments: int = 1,
    purchase_id: int | None = None,
    milk_receipt_id: int | None = None,
    settlement_id: int | None = None,
    trip_id: int | None = None,
) -> int:
    issue_date = issue_date or fmt.today()
    cat = category_id_ if category_id_ is not None else category_id(uow, category_code)
    return finance_repo.insert_payable(
        uow,
        {
            "description": description,
            "supplier_id": supplier_id,
            "category_id": cat,
            "source": source,
            "purchase_id": purchase_id,
            "milk_receipt_id": milk_receipt_id,
            "settlement_id": settlement_id,
            "trip_id": trip_id,
            "installment": installment,
            "total_installments": total_installments,
            "amount": fmt.money(amount),
            "issue_date": issue_date,
            "due_date": max(due_date, issue_date),
            "created_by": current_user_id(),
        },
    )


def create_receivable(
    uow: UnitOfWork,
    *,
    description: str,
    customer_id: int,
    amount,
    due_date: date,
    source: str,
    category_code: str | None = None,
    category_id_: int | None = None,
    sale_id: int | None = None,
    issue_date: date | None = None,
    installment: int = 1,
    total_installments: int = 1,
) -> int:
    issue_date = issue_date or fmt.today()
    cat = category_id_ if category_id_ is not None else category_id(uow, category_code)
    return finance_repo.insert_receivable(
        uow,
        {
            "description": description,
            "customer_id": customer_id,
            "category_id": cat,
            "source": source,
            "sale_id": sale_id,
            "installment": installment,
            "total_installments": total_installments,
            "amount": fmt.money(amount),
            "issue_date": issue_date,
            "due_date": max(due_date, issue_date),
            "created_by": current_user_id(),
        },
    )


def account_balance(uow: UnitOfWork, account_id: int) -> Decimal:
    return finance_repo.account_balance(uow, account_id) or ZERO


def default_account_for(uow: UnitOfWork, payment_method: str) -> int:
    """Cash → first cash account; any other method → first bank account."""
    account = finance_repo.first_account_of_type(uow, "cash" if payment_method == "cash" else "bank")
    if account is None:
        account = finance_repo.first_account_of_type(uow, "bank" if payment_method == "cash" else "cash")
    if account is None:
        raise BusinessRuleError("RN34", "Cadastre ao menos uma conta financeira (caixa ou banco).")
    return account


def post_entry(
    uow: UnitOfWork,
    *,
    account_id: int,
    type: str,
    amount,
    source: str,
    description: str,
    entry_date: date | None = None,
    category_id_: int | None = None,
    account_payable_id: int | None = None,
    account_receivable_id: int | None = None,
    sale_return_id: int | None = None,
    paired_entry_id: int | None = None,
    reversed_entry_id: int | None = None,
) -> int:
    """Insert a financial entry. RN34: accounts that do not allow negative balance are checked."""
    amount = fmt.money(amount)
    if amount <= 0:
        raise ValidationError("Valor do lançamento deve ser maior que zero.")
    account = finance_repo.lock_account(uow, account_id)
    if not account["active"]:
        raise BusinessRuleError("RN04", f"A conta {account['name']} está inativa.")
    if type == "outflow" and not account["allow_negative_balance"]:
        balance = account_balance(uow, account_id)
        if balance - amount < 0:
            raise BusinessRuleError(
                "RN34",
                f"Saldo insuficiente em {account['name']}: saldo {fmt.brl(balance)}, "
                f"saída de {fmt.brl(amount)}. Escolha outra conta ou faça uma transferência.",
            )
    return finance_repo.insert_entry(
        uow,
        {
            "entry_date": entry_date or fmt.today(),
            "financial_account_id": account_id,
            "type": type,
            "amount": amount,
            "category_id": category_id_,
            "source": source,
            "account_payable_id": account_payable_id,
            "account_receivable_id": account_receivable_id,
            "sale_return_id": sale_return_id,
            "paired_entry_id": paired_entry_id,
            "reversed_entry_id": reversed_entry_id,
            "description": description,
            "user_id": current_user_id(),
        },
    )


def _check_settlement_values(paid_on: date, interest, discount, base: Decimal) -> tuple[Decimal, Decimal]:
    interest, discount = fmt.money(interest or 0), fmt.money(discount or 0)
    if paid_on > fmt.today():
        raise BusinessRuleError("RN32", "A data da baixa não pode ser futura.")
    if interest < 0 or discount < 0:
        raise ValidationError("Juros e desconto não podem ser negativos.")
    if discount >= base:
        raise ValidationError("O desconto deve ser menor que o valor da conta.")
    return interest, discount


def settle_payable(uow: UnitOfWork, payable_id: int, paid_on: date, account_id: int,
                   interest=0, discount=0) -> int:
    """FIN-03 core: pay an open payable."""
    ap = finance_repo.lock_payable(uow, payable_id)
    if ap["status"] != "open":
        raise BusinessRuleError("RN32", "Esta conta não está em aberto.")
    interest, discount = _check_settlement_values(paid_on, interest, discount, ap["amount"])
    paid = ap["amount"] + interest - discount
    entry_id = post_entry(
        uow,
        account_id=account_id,
        type="outflow",
        amount=paid,
        source="payment",
        description=f"Pagamento: {ap['description']}",
        entry_date=paid_on,
        category_id_=ap["category_id"],
        account_payable_id=payable_id,
    )
    uow.update(
        "account_payable",
        payable_id,
        {
            "status": "paid",
            "paid_on": paid_on,
            "interest": interest,
            "discount": discount,
            "amount_paid": paid,
            "financial_account_id": account_id,
        },
    )
    return entry_id


def settle_receivable(uow: UnitOfWork, receivable_id: int, received_on: date, account_id: int,
                      interest=0, discount=0) -> int:
    """FIN-04 core: receive an open receivable (net of deductions from returns)."""
    ar = finance_repo.lock_receivable(uow, receivable_id)
    if ar["status"] != "open":
        raise BusinessRuleError("RN32", "Esta conta não está em aberto.")
    base = ar["amount"] - ar["deducted_amount"]
    interest, discount = _check_settlement_values(received_on, interest, discount, base)
    received = base + interest - discount
    entry_id = post_entry(
        uow,
        account_id=account_id,
        type="inflow",
        amount=received,
        source="receipt",
        description=f"Recebimento: {ar['description']}",
        entry_date=received_on,
        category_id_=ar["category_id"],
        account_receivable_id=receivable_id,
    )
    uow.update(
        "account_receivable",
        receivable_id,
        {
            "status": "received",
            "received_on": received_on,
            "interest": interest,
            "discount": discount,
            "amount_received": received,
            "financial_account_id": account_id,
        },
    )
    return entry_id


def reverse_entry(uow: UnitOfWork, entry_id: int, reason: str) -> int:
    entry = finance_repo.get_entry(uow, entry_id)
    return post_entry(
        uow,
        account_id=entry["financial_account_id"],
        type="outflow" if entry["type"] == "inflow" else "inflow",
        amount=entry["amount"],
        source="reversal",
        description=f"Estorno: {entry['description']} ({reason})",
        category_id_=entry["category_id"],
        account_payable_id=entry["account_payable_id"],
        account_receivable_id=entry["account_receivable_id"],
        sale_return_id=entry["sale_return_id"],
        reversed_entry_id=entry_id,
    )


def reverse_settlement(uow: UnitOfWork, kind: str, account_id_: int, reason: str) -> None:
    """Undo the payment/receipt of a title and reopen it (FIN-05 core)."""
    if kind == "payable":
        title = finance_repo.lock_payable(uow, account_id_)
        if title["status"] != "paid":
            raise BusinessRuleError("RN32", "Só é possível estornar contas pagas.")
        column, table = "account_payable_id", "account_payable"
        reset = {"paid_on": None, "amount_paid": None}
    else:
        title = finance_repo.lock_receivable(uow, account_id_)
        if title["status"] != "received":
            raise BusinessRuleError("RN32", "Só é possível estornar contas recebidas.")
        if title["deducted_amount"] >= title["amount"]:
            raise BusinessRuleError(
                "RN32", "Este título foi quitado por abatimento de devolução, não por recebimento: não há o que estornar.")
        column, table = "account_receivable_id", "account_receivable"
        reset = {"received_on": None, "amount_received": None}
    for entry in finance_repo.entries_of(uow, column, account_id_):
        reverse_entry(uow, entry["id"], reason)
    uow.update(table, account_id_, {"status": "open", "interest": 0, "discount": 0,
                                    "financial_account_id": None, **reset})


def cancel_title(uow: UnitOfWork, kind: str, title_id: int, reason: str) -> None:
    """Cancel an open payable/receivable (used by the originating modules)."""
    table = "account_payable" if kind == "payable" else "account_receivable"
    title = finance_repo.lock_payable(uow, title_id) if kind == "payable" else finance_repo.lock_receivable(uow, title_id)
    if title["status"] == "canceled":
        return
    if title["status"] != "open":
        raise BusinessRuleError(
            "RN27", "Há parcela já quitada. Estorne o pagamento/recebimento no Financeiro antes de cancelar."
        )
    uow.update(table, title_id, {"status": "canceled", "canceled_at": fmt.now(),
                                 "canceled_by": current_user_id(), "cancel_reason": reason})
