"""End-to-end integration test of the main business flow against a REAL PostgreSQL.

DESTRUCTIVE: the schema is dropped and recreated. Runs only when both are set:
    DATABASE_URL=postgresql://...  AGROLAC_TEST_RESET=1  pytest -q tests/test_integration.py
Never point it to your production (Supabase) database.
"""

from __future__ import annotations

import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (os.environ.get("DATABASE_URL") and os.environ.get("AGROLAC_TEST_RESET") == "1"),
    reason="set DATABASE_URL and AGROLAC_TEST_RESET=1 (destructive) to run integration tests",
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def admin():
    import psycopg

    from app.core.auth import CurrentUser, set_current_user
    from app.core.db import UnitOfWork

    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("drop schema if exists public cascade")
        conn.execute("create schema public")
        for f in sorted((ROOT / "database/migrations").glob("*.sql")):
            conn.execute(f.read_text())
        for f in sorted((ROOT / "database/seeds").glob("*.sql")):
            conn.execute(f.read_text())
    with UnitOfWork() as uow:
        uid = uow.insert("app_user", {"email": "admin@test.com", "name": "Admin", "role": "admin"})
    user = CurrentUser(id=uid, email="admin@test.com", name="Admin", role="admin")
    set_current_user(user)
    return user


def _q(sql, **p):
    from app.core.db import read

    with read() as uow:
        return uow.all(sql, **p)


def _product(code):
    return _q("select * from product where code = :c", c=code)[0]


def _balance(code):
    from app.core.db import read
    from app.services import stock_core

    with read() as uow:
        return stock_core.balance(uow, _product(code)["id"])


def test_full_dairy_flow(admin):
    from app.core import fmt
    from app.core.errors import BusinessRuleError
    from app.services import (finance_service, lookup_service, milk_service, milking_service, production_service,
                              purchase_service, sales_service, settlement_service, stock_service, trip_service)

    today = fmt.today()
    bank = next(a["id"] for a in lookup_service.financial_accounts() if a["type"] == "bank")

    # 1. Milking (own herd) -> raw milk stock
    animals = lookup_service.animals("lactating")
    res = milking_service.register_shift(today, "morning", [{"animal_id": a["id"], "liters": 15} for a in animals])
    assert res["total_liters"] == Decimal(15 * len(animals))
    assert _balance("LC-001") == Decimal(15 * len(animals))

    # 2. Producer milk: approved and rejected (antibiotic, RN06/RN08)
    producer = next(s for s in lookup_service.suppliers() if s["type"] == "milk_producer")
    ok = milk_service.register_receipt({"source": "producer", "supplier_id": producer["id"], "liters": 300,
                                        "antibiotic_test": "negative", "acidity_dornic": 16, "fat_pct": 3.8})
    bad = milk_service.register_receipt({"source": "producer", "supplier_id": producer["id"], "liters": 50,
                                         "antibiotic_test": "positive"})
    assert ok["status"] == "approved" and bad["status"] == "rejected"
    milk_total = Decimal(15 * len(animals) + 300)
    assert _balance("LC-001") == milk_total

    # 3. Purchase inputs and receive -> stock + payable
    sup = next(s for s in lookup_service.suppliers() if s["type"] == "inputs")
    items = [{"product_id": _product(c)["id"], "quantity": q, "unit_cost": cost}
             for c, q, cost in (("IN-COA", 2, 90), ("IN-CLO", 2, 25), ("IN-SAL", 50, 2.5), ("IN-EMB", 1000, 0.3))]
    order = purchase_service.create_order({"supplier_id": sup["id"], "order_date": today,
                                           "payment_terms": "installments", "installments": 2, "items": items})
    purchase_service.receive(order["id"], today, "NF 123")
    assert _balance("IN-SAL") == Decimal("50")
    assert len(_q("select id from account_payable where purchase_id = :p", p=order["id"])) == 2

    # 4. Production of queijo coalho: consumption, batch, whey by-product
    qc = _product("QC-001")
    po = production_service.create_order(qc["id"], 400, today)
    production_service.start_order(po["id"])
    assert _balance("LC-001") == milk_total - 400
    done = production_service.complete_order(po["id"], 39.5, 340)
    assert done is not None
    batch = _q("select * from batch where production_order_id = :p and kind = 'main'", p=po["id"])[0]
    assert batch["expires_on"] == today + timedelta(days=qc["shelf_life_days"])
    assert _balance("QC-001") == Decimal("39.5")
    assert _balance("SR-001") == Decimal("340")

    # 5. Counter sale (FEFO, change) and RN19 (never negative)
    sale = sales_service.counter_sale([{"product_id": qc["id"], "quantity": "1.5"}], "cash", amount_received=100)
    assert sale["change_amount"] == Decimal("100") - Decimal("1.5") * qc["retail_price"]
    with pytest.raises(BusinessRuleError):
        sales_service.counter_sale([{"product_id": qc["id"], "quantity": 1000}], "pix")
    assert _balance("QC-001") == Decimal("38")

    # 6. Wholesale order on credit, invoice, credit limit (RN23)
    customer = next(c for c in lookup_service.customers("wholesale") if c["payment_term_days"] > 0)
    order = sales_service.create_order(customer["id"], [{"product_id": qc["id"], "quantity": 10}],
                                       "installments", "bank_slip", 1)
    sales_service.invoice(order["id"])
    assert _balance("QC-001") == Decimal("28")
    recv = _q("select * from account_receivable where sale_id = :s", s=order["id"])
    assert len(recv) == 1 and recv[0]["status"] == "open"
    poor = min((c for c in lookup_service.customers("wholesale") if c["payment_term_days"] > 0),
               key=lambda c: c["credit_limit"])
    qty = int(poor["credit_limit"] / qc["wholesale_price"]) + 1  # just above the credit limit
    assert qty <= 28, "test data: needs a customer whose limit is below the available stock value"
    big = sales_service.create_order(poor["id"], [{"product_id": qc["id"], "quantity": qty}],
                                     "installments", "bank_slip", 1)
    with pytest.raises(BusinessRuleError) as exc:
        sales_service.invoice(big["id"])
    assert exc.value.rule == "RN23"

    # 7. Delivery trip: load, start, deliver, complete (freight payable)
    route_id = customer["route_id"]
    vehicle = lookup_service.vehicles("delivery")[0]
    driver = lookup_service.drivers()[0]
    trip = trip_service.create_trip("delivery", today, route_id, vehicle["id"], driver["id"], 1000)
    trip_service.add_sales(trip["id"], [order["id"]])
    trip_service.start_trip(trip["id"], 1000)
    trip_service.confirm_delivery(order["id"])
    trip_service.complete_trip(trip["id"], 1080, 75, 0)
    assert _q("select delivery_status from sale where id = :s", s=order["id"])[0]["delivery_status"] == "delivered"
    assert _q("select count(*) as n from account_payable where trip_id = :t", t=trip["id"])[0]["n"] == 1

    # 8. Cancel an invoiced, undelivered sale -> stock back to the same batch
    order2 = sales_service.create_order(customer["id"], [{"product_id": qc["id"], "quantity": 3}],
                                        "installments", "bank_slip", 1, None, None, True)
    assert _balance("QC-001") == Decimal("25")
    sales_service.cancel(order2["id"], "Cliente desistiu")
    assert _balance("QC-001") == Decimal("28")

    # 9. Producer settlement with fat bonus (RN10)
    rows = settlement_service.preview(today, today, producer["id"])
    assert rows and rows[0]["approved_liters"] == Decimal("300")
    st = settlement_service.confirm(producer["id"], today, today, today + timedelta(days=5))
    assert st["total_amount"] == Decimal("300") * (producer["base_price_per_liter"] + Decimal("0.05"))

    # 10. Finance: receive the receivable and check the bank balance moved
    before = next(a for a in finance_service.account_balances() if a["financial_account_id"] == bank)["balance"]
    finance_service.receive(recv[0]["id"], today, bank)
    after = next(a for a in finance_service.account_balances() if a["financial_account_id"] == bank)["balance"]
    assert after - before == recv[0]["amount"]

    # 11. Discard part of a batch and check the ledger
    stock_service.discard(qc["id"], batch["id"], 1, "damaged", "Queda no transporte")
    ledger = stock_service.ledger(qc["id"], today, today)
    assert any(m["type"] == "discard" for m in ledger)
    assert _balance("QC-001") == Decimal("27")

    # 12. Audit trail exists for writes (RN37)
    assert _q("select count(*) as n from audit_log")[0]["n"] > 10
