"""PRD-01..07 — production orders, batches and traceability (docs/02 §7)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.core import audit, fmt, settings
from app.core.auth import current_user, current_user_id, require_role
from app.core.db import UnitOfWork, lock_rows, read
from app.core.errors import BusinessRuleError, PermissionDenied, ValidationError
from app.core.validation import check_operation_date, validate
from app.repositories import production_repo, stock_repo
from app.schemas.production import CompleteOrderIn, ProductionOrderIn
from app.services import stock_core

ROLES_EDIT = ("manager", "production")
ROLES_VIEW = ("manager", "production", "sales", "finance")
ZERO = Decimal("0")


# --------------------------------------------------------------------------- simulation
def _unit_cost_of_batches(batches: list[dict]) -> Decimal:
    total_qty = sum((b["balance"] for b in batches), ZERO)
    if total_qty <= 0:
        return ZERO
    return sum((b["balance"] * b["unit_cost"] for b in batches), ZERO) / total_qty


def _simulate(uow: UnitOfWork, recipe: dict, raw_material_qty) -> dict:
    qty = fmt.quantity(raw_material_qty)
    factor = qty / recipe["base_quantity"]
    expected_qty = fmt.quantity(factor * recipe["expected_yield"])
    expected_by = (fmt.quantity(factor * recipe["expected_by_product"])
                   if recipe["by_product_id"] and recipe["expected_by_product"] is not None else None)

    items: list[dict] = []
    # raw material first
    if recipe["raw_material_tracks_batch"]:
        batches = stock_repo.sellable_batches(uow, recipe["raw_material_id"], fmt.today())
        balance = sum((b["balance"] for b in batches), ZERO)
        unit_cost = _unit_cost_of_batches(batches)
    else:
        balance = stock_repo.product_balance(uow, recipe["raw_material_id"])
        unit_cost = fmt.to_decimal(recipe["raw_material_average_cost"])
    items.append({
        "product_id": recipe["raw_material_id"], "name": recipe["raw_material_name"],
        "unit": recipe["raw_material_unit"], "required": qty, "balance": balance,
        "enough": balance >= qty, "unit_cost": fmt.to_decimal(unit_cost, 4),
        "est_cost": fmt.money(qty * unit_cost), "tracks_batch": recipe["raw_material_tracks_batch"],
        "is_raw_material": True,
    })
    for it in production_repo.recipe_items(uow, recipe["id"]):
        required = fmt.to_decimal(it["quantity"] * factor, 4)
        if it["tracks_batch"]:
            batches = stock_repo.sellable_batches(uow, it["product_id"], fmt.today())
            balance = sum((b["balance"] for b in batches), ZERO)
            cost = _unit_cost_of_batches(batches)
        else:
            balance = stock_repo.product_balance(uow, it["product_id"])
            cost = fmt.to_decimal(it["average_cost"])
        items.append({
            "product_id": it["product_id"], "name": it["name"], "unit": it["unit"], "required": required,
            "balance": balance, "enough": balance >= required, "unit_cost": fmt.to_decimal(cost, 4),
            "est_cost": fmt.money(required * cost), "tracks_batch": it["tracks_batch"], "is_raw_material": False,
        })
    total = sum((i["est_cost"] for i in items), ZERO)
    return {
        "recipe_id": recipe["id"],
        "recipe_version": recipe["version"],
        "product_id": recipe["product_id"],
        "product_name": recipe["product_name"],
        "product_unit": recipe["product_unit"],
        "raw_material_qty": qty,
        "expected_qty": expected_qty,
        "expected_by_product": expected_by,
        "by_product_name": recipe["by_product_name"],
        "by_product_unit": recipe["by_product_unit"],
        "expected_ratio": (recipe["base_quantity"] / recipe["expected_yield"]),
        "items": items,
        "total_est_cost": fmt.money(total),
        "unit_est_cost": fmt.to_decimal(total / expected_qty, 4) if expected_qty > 0 else ZERO,
        "all_enough": all(i["enough"] for i in items),
    }


@require_role(*ROLES_VIEW)
def simulate_recipe(recipe_id: int, raw_material_qty) -> dict:
    """CAD-FIC-05 — needs, balances and estimated cost for a raw-material quantity (no writes)."""
    if fmt.to_decimal(raw_material_qty) <= 0:
        raise ValidationError("Informe uma quantidade de matéria-prima maior que zero.")
    with read() as uow:
        recipe = production_repo.get_recipe(uow, recipe_id)
        return _simulate(uow, recipe, raw_material_qty)


@require_role(*ROLES_VIEW)
def active_recipe(product_id: int) -> dict | None:
    """Active recipe of a finished good (with raw-material/by-product names), or None."""
    with read() as uow:
        return production_repo.active_recipe(uow, product_id)


def _shortage_message(items: list[dict]) -> str:
    missing = [f"{i['name']} {fmt.qty(i['required'] - i['balance'], i['unit'])}"
               for i in items if not i["enough"]]
    return "; ".join(missing)


# --------------------------------------------------------------------------- PRD-01/02
@require_role(*ROLES_EDIT)
def create_order(product_id: int, raw_material_qty, planned_date: date, notes: str | None = None) -> dict:
    """PRD-01 — plan an order. Returns {id, code, warnings}. Shortages are warnings only."""
    dto = validate(ProductionOrderIn, dict(product_id=product_id, raw_material_qty=raw_material_qty,
                                           planned_date=planned_date, notes=notes))
    check_operation_date(dto.planned_date, allow_future_days=30, label="Data planejada")
    with UnitOfWork() as uow:
        product = stock_repo.get_product(uow, dto.product_id)
        if product["category"] != "finished_good" or not product["active"]:
            raise ValidationError("Escolha um produto acabado ativo.")
        recipe = production_repo.active_recipe(uow, dto.product_id)
        if recipe is None:
            raise BusinessRuleError("RN38", f"Cadastre a ficha técnica de {product['name']} antes de planejar a produção.")
        sim = _simulate(uow, recipe, dto.raw_material_qty)
        code = uow.next_number("OP")
        po_id = uow.insert("production_order", {
            "code": code,
            "recipe_id": recipe["id"],
            "product_id": dto.product_id,
            "planned_date": dto.planned_date,
            "raw_material_qty": sim["raw_material_qty"],
            "expected_qty": sim["expected_qty"],
            "notes": dto.notes,
            "created_by": current_user_id(),
        })
        audit.log(uow, "create", "production_order", po_id,
                  {"code": code, "product": product["name"], "raw_material_qty": sim["raw_material_qty"]})
    warnings = []
    if not sim["all_enough"]:
        warnings.append("Saldo insuficiente hoje: " + _shortage_message(sim["items"]))
    return {"id": po_id, "code": code, "warnings": warnings}


@require_role(*ROLES_EDIT)
def update_order(po_id: int, raw_material_qty, planned_date: date, notes: str | None = None) -> None:
    """PRD-02 — only planned orders can be changed."""
    with UnitOfWork() as uow:
        po = production_repo.get_order(uow, po_id, lock=True)
        if po["status"] != "planned":
            raise BusinessRuleError("RN03", "Só é possível alterar ordens planejadas.")
        dto = validate(ProductionOrderIn, dict(product_id=po["product_id"], raw_material_qty=raw_material_qty,
                                               planned_date=planned_date, notes=notes))
        check_operation_date(dto.planned_date, allow_future_days=30, label="Data planejada")
        recipe = production_repo.get_recipe(uow, po["recipe_id"])
        sim = _simulate(uow, recipe, dto.raw_material_qty)
        values = {"raw_material_qty": sim["raw_material_qty"], "expected_qty": sim["expected_qty"],
                  "planned_date": dto.planned_date, "notes": dto.notes}
        uow.update("production_order", po_id, values)
        audit.log(uow, "update", "production_order", po_id,
                  {k: {"before": po.get(k), "after": v} for k, v in values.items() if po.get(k) != v})


# --------------------------------------------------------------------------- PRD-03
@require_role(*ROLES_EDIT)
def start_order(po_id: int) -> None:
    """PRD-03 — consume raw material and inputs (RN13 all-or-nothing, RN14 FEFO for batches)."""
    with UnitOfWork() as uow:
        po = production_repo.get_order(uow, po_id, lock=True)
        if po["status"] != "planned":
            raise BusinessRuleError("RN03", "Só é possível iniciar ordens planejadas.")
        stock_core.refresh_expired(uow)
        recipe = production_repo.get_recipe(uow, po["recipe_id"])
        sim = _simulate(uow, recipe, po["raw_material_qty"])
        lock_rows(uow, "product", [i["product_id"] for i in sim["items"]])
        # re-check after locking
        sim = _simulate(uow, recipe, po["raw_material_qty"])
        if not sim["all_enough"]:
            raise BusinessRuleError("RN13", "Não dá para iniciar: falta " + _shortage_message(sim["items"])
                                    + ". Registre uma compra/recepção ou ajuste a quantidade.")
        for item in sim["items"]:
            required = fmt.quantity(item["required"])
            if required <= 0:
                continue
            if item["tracks_batch"]:
                for alloc in stock_core.allocate_fefo(uow, item["product_id"], required):
                    production_repo.insert_consumption(uow, {
                        "production_order_id": po_id, "product_id": item["product_id"], "batch_id": alloc.batch_id,
                        "planned_qty": alloc.quantity, "consumed_qty": alloc.quantity,
                        "unit_cost": alloc.unit_cost, "total_cost": fmt.money(alloc.quantity * alloc.unit_cost),
                    })
                    stock_core.add_movement(uow, product_id=item["product_id"], type="production_consumption",
                                            quantity=-alloc.quantity, unit_cost=alloc.unit_cost,
                                            batch_id=alloc.batch_id, production_order_id=po_id)
            else:
                product = stock_repo.lock_product(uow, item["product_id"])
                cost = fmt.to_decimal(product["average_cost"], 4)
                production_repo.insert_consumption(uow, {
                    "production_order_id": po_id, "product_id": item["product_id"], "batch_id": None,
                    "planned_qty": item["required"], "consumed_qty": required,
                    "unit_cost": cost, "total_cost": fmt.money(required * cost),
                })
                stock_core.add_movement(uow, product_id=item["product_id"], type="production_consumption",
                                        quantity=-required, unit_cost=cost, production_order_id=po_id)
        uow.execute("update production_order set status = 'in_progress', started_at = :now where id = :id",
                    now=fmt.now(), id=po_id)
        audit.log(uow, "update", "production_order", po_id, {"status": "in_progress",
                                                              "estimated_cost": sim["total_est_cost"]})


# --------------------------------------------------------------------------- PRD-04
def _batch_code(uow: UnitOfWork, product_code: str, day: date) -> str:
    prefix = product_code.split("-")[0].upper()
    stamp = day.strftime("%Y%m%d")
    seq = production_repo.next_batch_sequence(uow, prefix, stamp)
    return f"{prefix}-{stamp}-{seq:02d}"


@require_role(*ROLES_EDIT)
def complete_order(po_id: int, produced_qty, by_product_qty=None, deviation_reason: str | None = None) -> dict:
    """PRD-04 — register output, create the main batch (and by-product batch). Returns batch info."""
    dto = validate(CompleteOrderIn, dict(produced_qty=produced_qty, by_product_qty=by_product_qty,
                                         deviation_reason=deviation_reason))
    with UnitOfWork() as uow:
        po = production_repo.get_order(uow, po_id, lock=True)
        if po["status"] != "in_progress":
            raise BusinessRuleError("RN03", "Só é possível concluir ordens em produção.")
        recipe = production_repo.get_recipe(uow, po["recipe_id"])
        produced = fmt.quantity(dto.produced_qty)
        by_qty = fmt.quantity(dto.by_product_qty or 0)
        if by_qty > 0 and not recipe["by_product_id"]:
            raise ValidationError("Esta ficha técnica não gera subproduto.")

        expected = po["expected_qty"]
        deviation = abs(produced - expected) / expected * 100 if expected > 0 else ZERO
        max_dev = settings.get_decimal("production.max_yield_deviation_pct", "15", uow=uow)
        if deviation > max_dev and not dto.deviation_reason:
            raise BusinessRuleError(
                "RN16",
                f"Rendimento {fmt.num(deviation, 1)}% diferente do previsto (limite {fmt.num(max_dev, 0)}%). "
                "Informe a justificativa do desvio.",
            )

        consumed = production_repo.consumptions(uow, po_id)
        total_cost = fmt.money(sum((c["total_cost"] for c in consumed), ZERO))
        unit_cost = fmt.to_decimal(total_cost / produced, 4)
        actual_yield = fmt.to_decimal(po["raw_material_qty"] / produced, 4)
        today = fmt.today()

        stock_repo.lock_product(uow, recipe["product_id"])
        code = _batch_code(uow, recipe["product_code"], today)
        batch_id = production_repo.insert_batch(uow, {
            "code": code, "product_id": recipe["product_id"], "production_order_id": po_id, "kind": "main",
            "manufactured_on": today,
            "expires_on": today + timedelta(days=int(recipe["product_shelf_life_days"] or 1)),
            "initial_qty": produced, "unit_cost": unit_cost, "created_by": current_user_id(),
        })
        stock_core.add_movement(uow, product_id=recipe["product_id"], type="production_output", quantity=produced,
                                unit_cost=unit_cost, batch_id=batch_id, production_order_id=po_id)

        by_batch_id, by_code = None, None
        if by_qty > 0:
            stock_repo.lock_product(uow, recipe["by_product_id"])
            by_code = _batch_code(uow, recipe["by_product_code"], today)
            by_batch_id = production_repo.insert_batch(uow, {
                "code": by_code, "product_id": recipe["by_product_id"], "production_order_id": po_id,
                "kind": "by_product", "manufactured_on": today,
                "expires_on": today + timedelta(days=int(recipe["by_product_shelf_life_days"] or 1)),
                "initial_qty": by_qty, "unit_cost": 0, "created_by": current_user_id(),
            })
            stock_core.add_movement(uow, product_id=recipe["by_product_id"], type="by_product_output",
                                    quantity=by_qty, unit_cost=0, batch_id=by_batch_id, production_order_id=po_id)

        uow.execute(
            """update production_order set status = 'completed', completed_at = :now, produced_qty = :p,
                      by_product_qty = :b, actual_yield = :y, total_cost = :tc, unit_cost = :uc,
                      deviation_reason = :r where id = :id""",
            p=produced, b=by_qty if recipe["by_product_id"] else None, y=actual_yield, tc=total_cost,
            uc=unit_cost, r=dto.deviation_reason, id=po_id, now=fmt.now(),
        )
        audit.log(uow, "update", "production_order", po_id,
                  {"status": "completed", "produced_qty": produced, "batch": code, "by_product_batch": by_code,
                   "deviation_pct": fmt.to_decimal(deviation, 2)})
    return {"batch_id": batch_id, "batch_code": code, "by_product_batch_id": by_batch_id,
            "by_product_batch_code": by_code, "unit_cost": unit_cost, "actual_yield": actual_yield}


# --------------------------------------------------------------------------- PRD-05
@require_role(*ROLES_EDIT)
def cancel_order(po_id: int, reason: str, return_inputs: bool = False) -> None:
    """PRD-05 — planned: cancel; in progress: inputs become production loss (or returned, admin only)."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Informe o motivo do cancelamento.")
    with UnitOfWork() as uow:
        po = production_repo.get_order(uow, po_id, lock=True)
        if po["status"] == "completed":
            raise BusinessRuleError("RN03", "Ordem concluída não pode ser cancelada. Corrija o lote por descarte ou ajuste.")
        if po["status"] == "canceled":
            raise BusinessRuleError("RN03", "Esta ordem já está cancelada.")
        if return_inputs:
            user = current_user()
            if user is None or user.role != "admin":
                raise PermissionDenied("Somente o administrador pode devolver os insumos ao estoque.")
            if po["status"] == "in_progress":
                stock_core.reverse_origin(uow, "production_order_id", po_id, f"Cancelamento da {po['code']}: {reason}",
                                          update_average_cost=True)
        uow.execute(
            """update production_order set status = 'canceled', canceled_at = :now, canceled_by = :u,
                      cancel_reason = :r where id = :id""",
            u=current_user_id(), r=reason, id=po_id, now=fmt.now(),
        )
        audit.log(uow, "cancel", "production_order", po_id,
                  {"previous_status": po["status"], "reason": reason, "inputs_returned": return_inputs})


# --------------------------------------------------------------------------- PRD-06 queries
@require_role(*ROLES_VIEW)
def list_orders(statuses: list[str] | None = None, product_id: int | None = None, start: date | None = None,
                end: date | None = None, completed_on: date | None = None) -> list[dict]:
    with read() as uow:
        return production_repo.list_orders(uow, statuses, product_id, start, end, completed_on)


@require_role(*ROLES_VIEW)
def get_order(po_id: int) -> dict:
    """Order with ``consumptions`` and ``batches``."""
    with read() as uow:
        po = production_repo.get_order(uow, po_id)
        po["consumptions"] = production_repo.consumptions(uow, po_id)
        po["batches"] = production_repo.batches_of_order(uow, po_id)
        return po


@require_role(*ROLES_VIEW)
def list_batches(product_id: int | None = None, status: str | list[str] | None = None,
                 expires_within_days: int | None = None, only_with_balance: bool = False,
                 search: str | None = None) -> list[dict]:
    statuses = [status] if isinstance(status, str) else status
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow)
        return production_repo.list_batches(uow, product_id, statuses, expires_within_days, only_with_balance,
                                            search, fmt.today())


@require_role(*ROLES_VIEW)
def get_batch(batch_id: int) -> dict:
    with read() as uow:
        return production_repo.get_batch(uow, batch_id, fmt.today())


# --------------------------------------------------------------------------- PRD-07
@require_role(*ROLES_VIEW)
def trace_batch(batch_id: int) -> dict:
    """Backward (where it came from) and forward (where it went) traceability of a batch."""
    with read() as uow:
        batch = production_repo.get_batch(uow, batch_id, fmt.today())
        po = production_repo.get_order(uow, batch["production_order_id"])
        consumptions = production_repo.consumptions(uow, po["id"])
        ref_day = (po["started_at"].astimezone(fmt.TZ).date() if po["started_at"] else po["planned_date"])
        milk = production_repo.milk_receipts_window(uow, ref_day - timedelta(days=1), ref_day)
        sales = production_repo.batch_sales(uow, batch_id)
        returns = production_repo.batch_returns(uow, batch_id)
        used_in = production_repo.batch_used_in_production(uow, batch_id)
        sold = sum((s["quantity"] for s in sales), ZERO)
        return {
            "batch": batch,
            "order": po,
            "consumptions": consumptions,
            "milk_window": {"start": ref_day - timedelta(days=1), "end": ref_day, "sources": milk},
            "sales": sales,
            "returns": returns,
            "used_in_production": used_in,
            "sold_qty": sold,
        }


def label_data(batch_id: int) -> dict:
    """Data for the batch label PDF (any logged user that can view batches)."""
    return get_batch(batch_id)
