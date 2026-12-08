"""Generate months of realistic operating history THROUGH THE SERVICE LAYER.

Every operation goes through the same endpoints used by the screens, so all business
rules apply (stock never negative, FEFO, credit limits, quality rejection, etc.).
The application clock is simulated day by day (fmt.set_clock).

Usage:
    python scripts/generate_history.py --days 90 --admin-email you@gmail.com [--seed 42]

Prerequisite: database migrated with all seeds (python scripts/migrate.py).
Run it on a fresh database: it is not meant to be executed twice over the same period.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import random
import sys
import time
import tomllib
from collections import Counter
from datetime import date, datetime, time as dtime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if not os.environ.get("DATABASE_URL"):
    secrets = ROOT / ".streamlit" / "secrets.toml"
    if secrets.exists():
        os.environ["DATABASE_URL"] = tomllib.loads(secrets.read_text())["database"]["url"]

from app.core import fmt  # noqa: E402
from app.core.auth import CurrentUser, set_current_user  # noqa: E402
from app.core.db import UnitOfWork, read  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.services import (finance_service, lookup_service, milk_service, milking_service,  # noqa: E402
                          production_service, purchase_service, sales_service, settlement_service,
                          stock_core, stock_service, trip_service)

log = logging.getLogger("history")
STATS: Counter = Counter()
ERRORS: Counter = Counter()

# Seasonality of milk volume in the Pernambuco Agreste (rainy season ≈ Apr–Jul)
SEASON = {1: 0.85, 2: 0.88, 3: 0.97, 4: 1.08, 5: 1.18, 6: 1.24, 7: 1.20, 8: 1.06, 9: 0.95, 10: 0.86, 11: 0.80, 12: 0.82}

# Share of the raw milk balance sent to each product (by code)
MILK_MIX = {"QC-001": 0.45, "QM-001": 0.14, "MT-001": 0.08, "DL-001": 0.12, "IO-001": 0.15}
WHEY_MIX = {"RC-001": 0.50, "BL-001": 0.40}

# Reference purchase costs (R$) and which supplier sells each input
INPUT_COST = {"IN-COA": 95.0, "IN-CLO": 28.0, "IN-SAL": 2.5, "IN-ACU": 4.6, "IN-FER": 180.0, "IN-POL": 9.0,
              "IN-EMB": 0.35, "IN-POT": 0.85, "IN-G1L": 0.95, "IN-G05": 0.70,
              "RB-RAC": 2.1, "RB-SMI": 3.8, "RB-MED": 25.0}
PACKAGING = {"IN-EMB", "IN-POT", "IN-G1L", "IN-G05"}
LATE_PAYERS = {"Feira da Sulanca - Box 210", "Lanchonete Bom Sabor"}


# ------------------------------------------------------------------------------ helpers
def at(day: date, hour: int, minute: int = 0) -> None:
    """Move the simulated clock."""
    fmt.set_clock(datetime.combine(day, dtime(hour, minute), tzinfo=fmt.TZ))


def attempt(label: str, fn, *args, **kwargs):
    try:
        result = fn(*args, **kwargs)
        STATS[label] += 1
        return result
    except AppError as exc:
        ERRORS[label] += 1
        log.debug("%s skipped: %s", label, exc.message)
    except Exception:  # noqa: BLE001
        ERRORS[label + " (unexpected)"] += 1
        log.exception("%s failed unexpectedly", label)
    return None


def d(value: float, places: int = 3) -> Decimal:
    return fmt.to_decimal(round(value, places))


class World:
    """Master data loaded once."""

    def __init__(self):
        self.products = {p["code"]: p for p in lookup_service.products()}
        self.animals = lookup_service.animals("lactating")
        sup = lookup_service.suppliers()
        self.producers = [s for s in sup if s["type"] == "milk_producer"]
        self.milk_suppliers = [s for s in sup if s["type"] == "milk_supplier"]
        inputs = [s for s in sup if s["type"] == "inputs"]
        self.sup_dairy = next((s for s in inputs if "Laticinista" in s["name"]), inputs[0])
        self.sup_pack = next((s for s in inputs if "Embalagens" in s["name"]), inputs[0])
        self.sup_herd = next((s for s in inputs if "Agropecu" in s["name"]), inputs[-1])
        self.customers = lookup_service.customers("wholesale")
        self.routes_collection = lookup_service.routes("collection")
        self.routes_delivery = lookup_service.routes("delivery")
        self.vehicles_collection = lookup_service.vehicles("collection")
        self.vehicles_delivery = lookup_service.vehicles("delivery")
        self.drivers = lookup_service.drivers()
        accounts = lookup_service.financial_accounts()
        self.cash = next(a["id"] for a in accounts if a["type"] == "cash")
        self.bank = next(a["id"] for a in accounts if a["type"] == "bank")
        self.categories = {c["code"]: c["id"] for c in lookup_service.financial_categories() if c["code"]}
        self.recipes = {code: production_service.active_recipe(p["id"])
                        for code, p in self.products.items() if p["category"] == "finished_good"}
        self.odometer = {v["id"]: random.randint(40_000, 120_000) for v in
                         self.vehicles_collection + self.vehicles_delivery}
        # individual milk potential (liters/morning) per animal
        self.potential = {a["id"]: random.uniform(7, 17) for a in self.animals}
        self.customer_by_id = {c["id"]: c for c in self.customers}


def sellable(product_id: int) -> Decimal:
    with read() as uow:
        return stock_core.sellable_balance(uow, product_id)


def balance(product_id: int) -> Decimal:
    with read() as uow:
        return stock_core.balance(uow, product_id)


# ------------------------------------------------------------------------------ operations
def buy(w: World, day: date, items: list[tuple[str, float]], supplier: dict, installments: int = 1) -> None:
    lines = [{"product_id": w.products[c]["id"], "quantity": d(q), "unit_cost": d(INPUT_COST[c] * random.uniform(.95, 1.08), 4)}
             for c, q in items if q > 0]
    if not lines:
        return
    order = attempt("purchase order", purchase_service.create_order, {
        "supplier_id": supplier["id"], "order_date": day,
        "payment_terms": "installments" if installments > 1 else "cash",
        "installments": installments, "items": lines})
    if order:
        attempt("purchase receipt", purchase_service.receive, order["id"], day,
                f"NF {random.randint(1000, 99999)}", None, None if installments > 1 else w.bank)


def initial_stock(w: World, day: date) -> None:
    at(day, 8)
    buy(w, day, [("IN-COA", 6), ("IN-CLO", 6), ("IN-SAL", 120), ("IN-ACU", 600), ("IN-FER", 4), ("IN-POL", 300)],
        w.sup_dairy, installments=3)
    buy(w, day, [("IN-EMB", 4000), ("IN-POT", 1500), ("IN-G1L", 3000), ("IN-G05", 800)], w.sup_pack, installments=3)
    buy(w, day, [("RB-RAC", 3000), ("RB-SMI", 150), ("RB-MED", 20)], w.sup_herd, installments=2)


def milking(w: World, day: date) -> None:
    season = SEASON[day.month]
    for shift, hour, share in (("morning", 5, 1.0), ("afternoon", 15, 0.62)):
        at(day, hour, 30)
        readings = [{"animal_id": a["id"],
                     "liters": d(max(0.0, w.potential[a["id"]] * share * season * random.gauss(1, .08)), 1)}
                    for a in w.animals]
        attempt("milking shift", milking_service.register_shift, day, shift, readings,
                temperature_c=d(random.uniform(3.5, 6.5), 1), acidity_dornic=d(random.uniform(14.5, 17.5), 1),
                fat_pct=d(random.uniform(3.3, 4.1), 2), antibiotic_test="negative")


def producer_quality() -> dict:
    roll = random.random()
    q = {"antibiotic_test": "negative", "acidity_dornic": d(random.uniform(14.5, 17.8), 1),
         "temperature_c": d(random.uniform(3.0, 6.8), 1), "fat_pct": d(random.uniform(3.1, 4.0), 2)}
    if roll < 0.02:
        q["antibiotic_test"] = "positive"
    elif roll < 0.05:
        q["acidity_dornic"] = d(random.uniform(18.5, 21), 1)
    elif roll < 0.07:
        q["temperature_c"] = d(random.uniform(7.5, 10), 1)
    return q


def collection(w: World, day: date) -> None:
    season = SEASON[day.month]
    vehicle = w.vehicles_collection[0]
    for i, route in enumerate(w.routes_collection):
        at(day, 6 + i, 15)
        km = w.odometer[vehicle["id"]]
        trip = attempt("collection trip", trip_service.create_trip, "collection", day, route["id"], vehicle["id"],
                       w.drivers[i % len(w.drivers)]["id"], km)
        if not trip:
            continue
        attempt("trip start", trip_service.start_trip, trip["id"], km)
        for j, producer in enumerate(p for p in w.producers if p["route_id"] == route["id"]):
            at(day, 6 + i, 30 + j * 5)
            base = 60 + (producer["id"] * 37) % 140
            attempt("milk receipt", milk_service.register_receipt, {
                "source": "producer", "supplier_id": producer["id"], "received_at": fmt.now(),
                "shift": "morning", "liters": d(base * season * random.uniform(.85, 1.15), 1),
                "trip_id": trip["id"], **producer_quality()})
        distance = random.randint(45, 90)
        w.odometer[vehicle["id"]] += distance
        at(day, 9 + i, 30)
        attempt("trip complete", trip_service.complete_trip, trip["id"], w.odometer[vehicle["id"]],
                d(distance * 0.85, 2), 0)
    # third-party milk supplier twice a week, more in the dry season
    if day.weekday() in (1, 4) and w.milk_suppliers:
        at(day, 10)
        liters = 600 * (1.6 - season) * random.uniform(.9, 1.1)
        attempt("milk receipt", milk_service.register_receipt, {
            "source": "supplier", "supplier_id": w.milk_suppliers[0]["id"], "received_at": fmt.now(),
            "liters": d(liters, 1), "price_per_liter": d(2.55 + (1.2 - season) * .4, 4),
            "invoice_number": f"NF {random.randint(1000, 99999)}", **producer_quality()})


def ensure_inputs(w: World, day: date, sim: dict) -> None:
    dairy, pack = [], []
    for item in sim["items"][1:]:  # first item is the raw material
        if not item["enough"]:
            code = next(c for c, p in w.products.items() if p["id"] == item["product_id"])
            qty = float(item["required"]) * 25 - float(item["balance"])
            (pack if code in PACKAGING else dairy).append((code, max(qty, float(item["required"]))))
    if dairy:
        buy(w, day, dairy, w.sup_dairy, installments=2)
    if pack:
        buy(w, day, pack, w.sup_pack, installments=2)


def produce(w: World, day: date, code: str, raw_qty: float) -> None:
    recipe = w.recipes.get(code)
    if not recipe or raw_qty < 20:
        return
    raw_qty = round(raw_qty, 1)
    sim = production_service.simulate_recipe(recipe["id"], d(raw_qty, 1))
    if not all(i["enough"] for i in sim["items"][1:]):
        ensure_inputs(w, day, sim)
    at(day, 10)
    order = attempt("production order", production_service.create_order, w.products[code]["id"], d(raw_qty, 1), day)
    if not order:
        return
    if attempt("production start", production_service.start_order, order["id"]) is None and \
            production_service.get_order(order["id"])["status"] != "in_progress":
        attempt("production cancel", production_service.cancel_order, order["id"], "Falta de insumos")
        return
    at(day, 16, 30)
    factor = random.gauss(1.0, 0.045)
    produced = float(sim["expected_qty"]) * factor
    unit = w.products[code]["unit"]
    produced = round(produced) if unit == "un" else round(produced, 2)
    by_qty = float(sim["expected_by_product"] or 0) * random.uniform(.95, 1.02)
    reason = "Variação de gordura/sólidos do leite do dia" if abs(factor - 1) * 100 > 14 else None
    attempt("production complete", production_service.complete_order, order["id"], d(max(produced, 1), 3),
            d(by_qty, 1) if by_qty else None, reason)


def production(w: World, day: date) -> None:
    milk = float(balance(w.products["LC-001"]["id"])) * 0.95
    for code, share in MILK_MIX.items():
        produce(w, day, code, milk * share)
    whey = float(sellable(w.products["SR-001"]["id"]))
    for code, share in WHEY_MIX.items():
        produce(w, day, code, whey * share)


def herd(w: World, day: date) -> None:
    at(day, 6)
    ration = w.products["RB-RAC"]
    need = 8 * len(w.animals)
    if float(balance(ration["id"])) < need * 4:
        buy(w, day, [("RB-RAC", need * 30), ("RB-SMI", 40)], w.sup_herd, installments=2)
    attempt("herd internal use", stock_service.internal_use, ration["id"], d(need, 1), day, "Trato diário")
    if day.day == 20:
        attempt("herd internal use", stock_service.internal_use, w.products["RB-MED"]["id"], 2, day,
                "Vermifugação/vacinas")


def counter_sales(w: World, day: date) -> None:
    catalog = [p for p in sales_service.catalog() if p["available"] > 0]
    if not catalog:
        return
    count = random.randint(3, 6) if day.weekday() == 6 else random.randint(7, 15)
    for _ in range(count):
        at(day, random.randint(7, 18), random.randint(0, 59))
        items = []
        for p in random.sample(catalog, k=min(len(catalog), random.choice((1, 1, 2, 2, 3)))):
            q = random.randint(1, 3) if p["unit"] == "un" else round(random.uniform(0.25, 1.6), 3)
            if q <= float(p["available"]) * 0.5:
                items.append({"product_id": p["id"], "quantity": d(q)})
        if not items:
            continue
        method = random.choices(["cash", "pix", "debit_card", "credit_card"], [45, 35, 12, 8])[0]
        received = None
        if method == "cash":
            est = sum(float(i["quantity"]) * float(next(p["retail_price"] for p in catalog if p["id"] == i["product_id"]))
                      for i in items)
            received = d(math.ceil(est / 10) * 10 + random.choice((0, 0, 10, 50)), 2)
        attempt("counter sale", sales_service.counter_sale, items, method, received)


def wholesale(w: World, day: date) -> None:
    if day.weekday() == 6:
        return
    catalog = {p["id"]: p for p in sales_service.catalog() if p["available"] > 0}
    if not catalog:
        return
    for customer in random.sample(w.customers, k=min(len(w.customers), random.randint(2, 5))):
        at(day, random.randint(8, 11), random.randint(0, 59))
        items = []
        scale = 2.0 if customer["credit_limit"] >= 10_000 else 1.0
        for pid in random.sample(list(catalog), k=min(len(catalog), random.randint(2, 4))):
            p = catalog[pid]
            q = random.randint(6, 36) * scale if p["unit"] == "un" else round(random.uniform(4, 22) * scale, 1)
            q = min(q, float(p["available"]) * 0.3)
            if p["unit"] == "un":
                q = math.floor(q)
            if q >= 1:
                items.append({"product_id": pid, "quantity": d(q)})
        if not items:
            continue
        terms = "installments" if customer["payment_term_days"] > 0 else "cash"
        method = "bank_slip" if terms == "installments" else random.choice(["pix", "cash"])
        attempt("wholesale order", sales_service.create_order, customer["id"], items, terms, method, 1, None,
                None, True)


def deliveries(w: World, day: date) -> None:
    if day.weekday() == 6:
        return
    pending = trip_service.pending_deliveries()
    for i, route in enumerate(w.routes_delivery):
        sales = [s for s in pending if s["route_id"] == route["id"]]
        if not sales:
            continue
        vehicle = w.vehicles_delivery[i % len(w.vehicles_delivery)]
        at(day, 12, 30 + i * 5)
        trip = attempt("delivery trip", trip_service.create_trip, "delivery", day, route["id"], vehicle["id"],
                       w.drivers[(i + 1) % len(w.drivers)]["id"], w.odometer[vehicle["id"]])
        if not trip:
            continue
        load, chosen = 0.0, []
        cap = float(vehicle["capacity_kg"] or 1000)
        for s in sales:
            if load + float(s["weight_kg"]) <= cap:
                chosen.append(s["id"])
                load += float(s["weight_kg"])
        if not chosen or not attempt("trip load", trip_service.add_sales, trip["id"], chosen):
            attempt("trip cancel", trip_service.cancel_trip, trip["id"], "Sem carga")
            continue
        attempt("trip start", trip_service.start_trip, trip["id"], w.odometer[vehicle["id"]])
        for sale_id in chosen:
            at(day, random.randint(13, 17), random.randint(0, 59))
            if random.random() < 0.04:  # damaged item returned on delivery
                items = sales_service.returnable_items(sale_id)
                if items:
                    it = items[0]
                    qty = d(max(float(it["available"]) * 0.3, 0.5), 3) if it.get("unit") != "un" \
                        else d(max(math.floor(float(it["available"]) * 0.3), 1), 0)
                    qty = min(qty, fmt.quantity(it["available"]))
                    attempt("sale return", sales_service.register_return, sale_id,
                            [{"sale_item_id": it["sale_item_id"], "batch_id": it["batch_id"], "quantity": qty}],
                            "damaged", "deduction", None, "Avaria no transporte")
            attempt("delivery", trip_service.confirm_delivery, sale_id)
        distance = random.randint(30, 180)
        w.odometer[vehicle["id"]] += distance
        at(day, 18)
        attempt("trip complete", trip_service.complete_trip, trip["id"], w.odometer[vehicle["id"]],
                d(distance * 0.95, 2), d(random.choice((0, 0, 15, 30)), 2))


def finance(w: World, day: date) -> None:
    at(day, 17, 30)
    for r in finance_service.list_receivables("open", due_end=day):
        late = w.customer_by_id.get(r["customer_id"], {}).get("name") in LATE_PAYERS
        chance = (0.25 if late else 0.75) if r["due_date"] >= day else (0.10 if late else 0.40)
        if random.random() < chance:
            attempt("receivable received", finance_service.receive, r["id"], day, w.bank)
    for p in finance_service.list_payables("open", due_end=day):
        attempt("payable paid", finance_service.pay, p["id"], day, w.bank)

    if day.day == 5:  # monthly fixed expenses
        for code, desc, amount in (("PAYROLL", "Folha de pagamento", 9800), ("ENERGY", "Energia elétrica", 1900),
                                   ("WATER", "Água", 320), ("FIREWOOD", "Lenha da caldeira", 1300),
                                   ("MAINTENANCE", "Manutenção de equipamentos", 450)):
            attempt("manual payable", finance_service.create_manual_payable, {
                "description": f"{desc} {day:%m/%Y}", "category_id": w.categories[code],
                "amount": d(amount * random.uniform(.92, 1.1), 2), "issue_date": day,
                "first_due_date": day + timedelta(days=5), "installments": 1, "interval_days": 30})

    if day.weekday() == 5:  # Saturday: deposit cash in the bank
        cash = next((a for a in finance_service.account_balances() if a["financial_account_id"] == w.cash), None)
        bal = float(cash["balance"]) if cash else 0.0
        if bal > 1500:
            attempt("transfer", finance_service.transfer, w.cash, w.bank, d(bal - 300, 2), day, "Depósito semanal do caixa")


def settlements(w: World, day: date) -> None:
    if day.day == 16:
        start, end = day.replace(day=1), day.replace(day=15)
    elif day.day == 1:
        end = day - timedelta(days=1)
        start = end.replace(day=16)
    else:
        return
    at(day, 9)
    for row in settlement_service.preview(start, end):
        attempt("producer settlement", settlement_service.confirm, row["supplier_id"], start, end,
                day + timedelta(days=5), "Fechamento quinzenal")


def discard_expired(day: date) -> None:
    at(day, 19)
    expired = stock_service.alerts()["expired"]
    if expired:
        attempt("discard expired", stock_service.discard_expired, [b["batch_id"] for b in expired],
                "Descarte de lotes vencidos")


# ------------------------------------------------------------------------------ main
def ensure_admin(email: str) -> CurrentUser:
    email = email.strip().lower()
    with UnitOfWork() as uow:
        row = uow.one("select id, email, name, role from app_user where email = :e", e=email)
        if row is None:
            uid = uow.insert("app_user", {"email": email, "name": email.split("@")[0], "role": "admin"})
            row = {"id": uid, "email": email, "name": email.split("@")[0], "role": "admin"}
        elif row["role"] != "admin":
            sys.exit(f"{email} exists but is not admin (history backdating needs an admin).")
    return CurrentUser(id=row["id"], email=row["email"], name=row["name"], role="admin")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--admin-email", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    random.seed(args.seed)

    set_current_user(ensure_admin(args.admin_email))
    end = fmt.today() - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)
    at(start, 7)
    w = World()
    if not w.animals or not w.producers or not w.customers:
        sys.exit("Master data missing: run scripts/migrate.py (with demo seed) first.")

    print(f"Generating history {start:%d/%m/%Y} → {end:%d/%m/%Y} ({args.days} days)...")
    initial_stock(w, start)
    t0 = time.monotonic()
    day = start
    while day <= end:
        herd(w, day)
        milking(w, day)
        collection(w, day)
        production(w, day)
        wholesale(w, day)
        counter_sales(w, day)
        deliveries(w, day)
        settlements(w, day)
        finance(w, day)
        discard_expired(day)
        lookup_service.invalidate()
        elapsed = time.monotonic() - t0
        done = (day - start).days + 1
        print(f"  {day:%d/%m/%Y}  [{done}/{args.days}]  {elapsed / done:.1f}s/dia", flush=True)
        day += timedelta(days=1)

    fmt.set_clock(None)
    print("\nOperations:")
    for k, v in sorted(STATS.items()):
        print(f"  {k:<28} {v}")
    if ERRORS:
        print("\nSkipped by business rules (expected in a realistic simulation):")
        for k, v in sorted(ERRORS.items()):
            print(f"  {k:<28} {v}")


if __name__ == "__main__":
    main()
