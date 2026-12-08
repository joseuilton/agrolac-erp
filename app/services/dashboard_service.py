"""PNL-01 — daily summary for the home page, and the analytics preview (2nd evaluation)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.core import fmt, settings
from app.core.auth import require_role
from app.core.db import UnitOfWork, read
from app.repositories import dashboard_repo
from app.services import stock_core

ALL_ROLES = ("manager", "production", "sales", "finance")


@require_role(*ALL_ROLES)
def summary(day: date | None = None) -> dict:
    """Everything the home page needs in one call. Marks expired batches first (RN20)."""
    day = day or fmt.today()
    with UnitOfWork() as uow:
        stock_core.refresh_expired(uow)

    with read() as uow:
        expiry_days = settings.get_int("stock.expiry_alert_days", 5, uow=uow)
        tolerance = settings.get_int("finance.overdue_tolerance_days", 5, uow=uow)

        milk = dashboard_repo.milk_on(uow, day)
        total_received = milk["approved_liters"] + milk["rejected_liters"]
        milk["rejected_pct"] = (milk["rejected_liters"] / total_received * 100) if total_received else Decimal(0)
        milk["own_pct"] = (milk["own_liters"] / milk["approved_liters"] * 100) if milk["approved_liters"] else Decimal(0)
        milk["raw_balance"] = dashboard_repo.raw_milk_balance(uow)["balance"]

        sales = dashboard_repo.sales_on(uow, day)
        yesterday = sales["yesterday_total"]
        sales["delta_pct"] = (float((sales["total"] - yesterday) / yesterday * 100) if yesterday else None)
        sales["counter_pct"] = (sales["counter_total"] / sales["total"] * 100) if sales["total"] else Decimal(0)

        return {
            "day": day,
            "milk": milk,
            "production": dashboard_repo.production_on(uow, day),
            "sales": sales,
            "logistics": dashboard_repo.logistics(uow),
            "finance": dashboard_repo.finance_on(uow, day),
            "alerts": dashboard_repo.alerts(uow, day, expiry_days, tolerance) | {"expiry_days": expiry_days},
            "series": dashboard_repo.last_days_series(uow, day - timedelta(days=6), day),
        }


@require_role("manager")
def analytics_preview(months: int = 6) -> dict:
    """Data for the 2nd-evaluation preview page, straight from the analytical views."""
    months = max(1, min(int(months), 24))
    today = fmt.today()
    with read() as uow:
        return {
            "revenue_by_channel": dashboard_repo.monthly_revenue_by_channel(uow, today, months),
            "margin_by_product": dashboard_repo.margin_by_product(uow, today, months),
            "milk_by_source": dashboard_repo.milk_by_source_month(uow, today, months),
            "yield_by_product": dashboard_repo.yield_by_product(uow, today, months),
            "overdue_by_customer": dashboard_repo.overdue_by_customer(uow, today),
        }
