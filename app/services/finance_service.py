"""FIN-01..09 — payables, receivables, settlements, transfers and cash flow (docs/02 §11)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core import audit, fmt
from app.core.auth import require_role
from app.core.db import UnitOfWork, lock_rows, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import finance_query_repo, finance_repo
from app.schemas.finance import ManualPayableIn, ManualReceivableIn, SettlementIn, TransferIn
from app.services import finance_core

ROLES = ("manager", "finance")
GROUPINGS = ("day", "week", "month")


# --------------------------------------------------------------------------- FIN-01 lists
@require_role(*ROLES)
def list_payables(situation: str | None = "open", due_start: date | None = None, due_end: date | None = None,
                  supplier_id: int | None = None, category_id: int | None = None, source: str | None = None,
                  search: str | None = None) -> list[dict]:
    """``situation``: open (incl. overdue) | overdue | settled | canceled | all."""
    with read() as uow:
        return finance_query_repo.list_payables(uow, fmt.today(), situation, due_start, due_end, supplier_id,
                                                category_id, source, search)


@require_role(*ROLES)
def list_receivables(situation: str | None = "open", due_start: date | None = None, due_end: date | None = None,
                     customer_id: int | None = None, category_id: int | None = None, source: str | None = None,
                     search: str | None = None) -> list[dict]:
    with read() as uow:
        return finance_query_repo.list_receivables(uow, fmt.today(), situation, due_start, due_end, customer_id,
                                                   category_id, source, search)


@require_role(*ROLES)
def summary_payables() -> dict:
    with read() as uow:
        return finance_query_repo.summary_payables(uow, fmt.today())


@require_role(*ROLES)
def summary_receivables() -> dict:
    with read() as uow:
        return finance_query_repo.summary_receivables(uow, fmt.today())


@require_role(*ROLES)
def title_entries(kind: str, title_id: int) -> list[dict]:
    """Financial entries (payments, receipts, reversals) of a title."""
    with read() as uow:
        if kind == "payable":
            return finance_query_repo.payable_entries(uow, title_id)
        return finance_query_repo.receivable_entries(uow, title_id)


# --------------------------------------------------------------------------- FIN-02 manual titles
def _check_due(issue: date, first_due: date) -> None:
    if first_due < issue:
        raise ValidationError("O 1º vencimento não pode ser anterior à emissão.", {"first_due_date": "inválido"})


def _check_category(uow: UnitOfWork, category_id: int, expected_type: str) -> None:
    cat = finance_repo.get_category(uow, category_id)
    if not cat["active"]:
        raise BusinessRuleError("RN04", f"A categoria {cat['name']} está inativa.")
    if cat["type"] != expected_type:
        kind = "despesa" if expected_type == "expense" else "receita"
        raise ValidationError(f"Escolha uma categoria de {kind}.", {"category_id": "tipo incorreto"})


@require_role(*ROLES)
def create_manual_payable(data: dict) -> list[int]:
    dto = validate(ManualPayableIn, data)
    _check_due(dto.issue_date, dto.first_due_date)
    with UnitOfWork() as uow:
        _check_category(uow, dto.category_id, "expense")
        if dto.supplier_id is not None:
            uow.one_or_404("select id from supplier where id = :id and active",
                           "Fornecedor não encontrado ou inativo.", id=dto.supplier_id)
        parts = finance_core.split_installments(dto.amount, dto.installments)
        dues = finance_core.installment_dates(dto.first_due_date, dto.installments, dto.interval_days)
        ids = []
        for i, (value, due) in enumerate(zip(parts, dues), start=1):
            suffix = f" ({i}/{dto.installments})" if dto.installments > 1 else ""
            ids.append(finance_core.create_payable(
                uow, description=dto.description + suffix, amount=value, due_date=due, source="manual",
                category_id_=dto.category_id, supplier_id=dto.supplier_id, issue_date=dto.issue_date,
                installment=i, total_installments=dto.installments))
        audit.log(uow, "create", "account_payable", ids[0],
                  {"manual": True, "amount": dto.amount, "installments": dto.installments, "ids": ids})
        return ids


@require_role(*ROLES)
def create_manual_receivable(data: dict) -> list[int]:
    dto = validate(ManualReceivableIn, data)
    _check_due(dto.issue_date, dto.first_due_date)
    with UnitOfWork() as uow:
        _check_category(uow, dto.category_id, "income")
        uow.one_or_404("select id from customer where id = :id and active",
                       "Cliente não encontrado ou inativo.", id=dto.customer_id)
        parts = finance_core.split_installments(dto.amount, dto.installments)
        dues = finance_core.installment_dates(dto.first_due_date, dto.installments, dto.interval_days)
        ids = []
        for i, (value, due) in enumerate(zip(parts, dues), start=1):
            suffix = f" ({i}/{dto.installments})" if dto.installments > 1 else ""
            ids.append(finance_core.create_receivable(
                uow, description=dto.description + suffix, customer_id=dto.customer_id, amount=value,
                due_date=due, source="manual", category_id_=dto.category_id, issue_date=dto.issue_date,
                installment=i, total_installments=dto.installments))
        audit.log(uow, "create", "account_receivable", ids[0],
                  {"manual": True, "amount": dto.amount, "installments": dto.installments, "ids": ids})
        return ids


# --------------------------------------------------------------------------- FIN-03 / FIN-04 settlements
def _settlement(data: dict) -> SettlementIn:
    dto = validate(SettlementIn, data)
    check_operation_date(dto.on_date, label="Data da baixa")
    return dto


@require_role(*ROLES)
def pay(payable_id: int, paid_on: date, financial_account_id: int, interest=0, discount=0) -> int:
    dto = _settlement(dict(on_date=paid_on, financial_account_id=financial_account_id,
                           interest=interest, discount=discount))
    with UnitOfWork() as uow:
        entry_id = finance_core.settle_payable(uow, payable_id, dto.on_date, dto.financial_account_id,
                                               dto.interest, dto.discount)
        audit.log(uow, "update", "account_payable", payable_id,
                  {"action": "pay", "entry_id": entry_id, "account_id": dto.financial_account_id,
                   "interest": dto.interest, "discount": dto.discount})
        return entry_id


@require_role(*ROLES)
def receive(receivable_id: int, received_on: date, financial_account_id: int, interest=0, discount=0) -> int:
    dto = _settlement(dict(on_date=received_on, financial_account_id=financial_account_id,
                           interest=interest, discount=discount))
    with UnitOfWork() as uow:
        entry_id = finance_core.settle_receivable(uow, receivable_id, dto.on_date, dto.financial_account_id,
                                                  dto.interest, dto.discount)
        audit.log(uow, "update", "account_receivable", receivable_id,
                  {"action": "receive", "entry_id": entry_id, "account_id": dto.financial_account_id,
                   "interest": dto.interest, "discount": dto.discount})
        return entry_id


@require_role(*ROLES)
def receive_many(receivable_ids: list[int], received_on: date, financial_account_id: int) -> int:
    """Bulk receipt (customer paying several titles at once). All-or-nothing. Returns count."""
    ids = sorted({int(i) for i in receivable_ids})
    if not ids:
        raise ValidationError("Selecione ao menos um título.")
    dto = _settlement(dict(on_date=received_on, financial_account_id=financial_account_id))
    with UnitOfWork() as uow:
        for rid in ids:
            entry_id = finance_core.settle_receivable(uow, rid, dto.on_date, dto.financial_account_id)
            audit.log(uow, "update", "account_receivable", rid,
                      {"action": "receive", "bulk": True, "entry_id": entry_id})
        return len(ids)


# --------------------------------------------------------------------------- FIN-05 reverse
@require_role("manager")
def reverse(kind: str, title_id: int, reason: str) -> None:
    """Undo a payment/receipt (manager/admin only, RN32)."""
    if kind not in ("payable", "receivable"):
        raise ValidationError("Tipo de conta inválido.")
    if not (reason or "").strip():
        raise ValidationError("Informe o motivo do estorno.")
    with UnitOfWork() as uow:
        finance_core.reverse_settlement(uow, kind, title_id, reason.strip())
        audit.log(uow, "reverse", "account_payable" if kind == "payable" else "account_receivable",
                  title_id, {"reason": reason.strip()})


# --------------------------------------------------------------------------- FIN-06 cancel manual
@require_role(*ROLES)
def cancel_manual(kind: str, title_id: int, reason: str) -> None:
    """Only manual titles. Titles generated by other modules are canceled there (consistency)."""
    if kind not in ("payable", "receivable"):
        raise ValidationError("Tipo de conta inválido.")
    if not (reason or "").strip():
        raise ValidationError("Informe o motivo do cancelamento.")
    table = "account_payable" if kind == "payable" else "account_receivable"
    with UnitOfWork() as uow:
        title = uow.one_or_404(f"select id, source, status from {table} where id = :id for update",
                               "Conta não encontrada.", id=title_id)
        if title["source"] != "manual":
            raise BusinessRuleError(
                "RN03", "Esta conta foi gerada por outro módulo. Cancele o documento de origem "
                        "(compra, venda, fechamento ou viagem).")
        if title["status"] != "open":
            raise BusinessRuleError("RN32", "Só é possível cancelar contas em aberto.")
        finance_core.cancel_title(uow, kind, title_id, reason.strip())
        audit.log(uow, "cancel", table, title_id, {"reason": reason.strip()})


# --------------------------------------------------------------------------- FIN-07 transfer
@require_role(*ROLES)
def transfer(from_id: int, to_id: int, amount, on_date: date, description: str | None = None) -> tuple[int, int]:
    dto = validate(TransferIn, dict(from_account_id=from_id, to_account_id=to_id, amount=amount,
                                    on_date=on_date, description=description))
    if dto.from_account_id == dto.to_account_id:
        raise ValidationError("Origem e destino devem ser contas diferentes.")
    check_operation_date(dto.on_date, label="Data da transferência")
    with UnitOfWork() as uow:
        lock_rows(uow, "financial_account", [dto.from_account_id, dto.to_account_id])  # id order (C4)
        src = finance_repo.lock_account(uow, dto.from_account_id)
        dst = finance_repo.lock_account(uow, dto.to_account_id)
        text = dto.description or f"Transferência {src['name']} → {dst['name']}"
        out_id = finance_core.post_entry(uow, account_id=src["id"], type="outflow", amount=dto.amount,
                                         source="transfer", description=text, entry_date=dto.on_date)
        in_id = finance_core.post_entry(uow, account_id=dst["id"], type="inflow", amount=dto.amount,
                                        source="transfer", description=text, entry_date=dto.on_date,
                                        paired_entry_id=out_id)
        uow.execute("update financial_entry set paired_entry_id = :p where id = :id", p=in_id, id=out_id)
        audit.log(uow, "create", "financial_entry", out_id,
                  {"transfer": True, "from": src["name"], "to": dst["name"], "amount": dto.amount})
        return out_id, in_id


# --------------------------------------------------------------------------- FIN-08 cash flow
@require_role(*ROLES)
def cash_flow(start: date, end: date, financial_account_id: int | None = None, grouping: str = "day") -> dict:
    """Realized (entries) + forecast (open titles) series with cumulative balance.

    Returns ``{opening_balance, rows: [{bucket, inflows, outflows, forecast_inflows, forecast_outflows,
    net, balance, is_forecast_only}], categories: [...], totals: {...}}``.
    Forecast includes only titles that are not yet settled (from today on; overdue go to today).
    The forecast is consolidated (titles have no account until settled).
    """
    if grouping not in GROUPINGS:
        raise ValidationError("Agrupamento inválido.")
    if end < start:
        raise ValidationError("A data final deve ser posterior à inicial.")
    with read() as uow:
        opening = fmt.money(finance_query_repo.balance_before(uow, start, financial_account_id))
        realized = finance_query_repo.realized_by_bucket(uow, start, end, financial_account_id, grouping)
        today = fmt.today()
        forecast = finance_query_repo.forecast_by_bucket(uow, today, end, grouping, start) if end >= today else []
        categories = finance_query_repo.realized_by_category(uow, start, end, financial_account_id)

    buckets: dict[date, dict] = {}

    def slot(b: date) -> dict:
        return buckets.setdefault(b, {"bucket": b, "inflows": Decimal(0), "outflows": Decimal(0),
                                      "forecast_inflows": Decimal(0), "forecast_outflows": Decimal(0)})

    for r in realized:
        s = slot(r["bucket"])
        s["inflows"] += r["inflows"]
        s["outflows"] += r["outflows"]
    for r in forecast:
        s = slot(r["bucket"])
        s["forecast_inflows"] += r["inflows"]
        s["forecast_outflows"] += r["outflows"]

    rows, balance = [], opening
    for b in sorted(buckets):
        s = buckets[b]
        s["net"] = s["inflows"] - s["outflows"] + s["forecast_inflows"] - s["forecast_outflows"]
        balance += s["net"]
        s["balance"] = balance
        s["is_forecast_only"] = s["inflows"] == 0 and s["outflows"] == 0
        rows.append(s)

    totals = {
        "inflows": sum((r["inflows"] for r in rows), Decimal(0)),
        "outflows": sum((r["outflows"] for r in rows), Decimal(0)),
        "forecast_inflows": sum((r["forecast_inflows"] for r in rows), Decimal(0)),
        "forecast_outflows": sum((r["forecast_outflows"] for r in rows), Decimal(0)),
    }
    totals["closing_balance"] = balance
    return {"opening_balance": opening, "rows": rows, "categories": categories, "totals": totals}


# --------------------------------------------------------------------------- FIN-09 balances
@require_role(*ROLES)
def account_balances() -> list[dict]:
    with read() as uow:
        return finance_query_repo.account_balances(uow)
