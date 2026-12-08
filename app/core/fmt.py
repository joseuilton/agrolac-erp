"""pt-BR formatting helpers and local time (America/Recife)."""

from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Recife")

_WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
           "agosto", "setembro", "outubro", "novembro", "dezembro"]


_clock: ContextVar[datetime | None] = ContextVar("simulated_clock", default=None)


def set_clock(moment: datetime | None):
    """Simulate the application clock (history generation, tests). Returns a reset token."""
    if moment is not None and moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    return _clock.set(moment)


def reset_clock(token) -> None:
    _clock.reset(token)


def now() -> datetime:
    """Application clock. ALWAYS use it (never SQL now()/current_date) for business dates."""
    return _clock.get() or datetime.now(TZ)


def today() -> date:
    return now().date()


def to_decimal(value, places: int | None = None) -> Decimal:
    if value is None or value == "":
        dec = Decimal("0")
    elif isinstance(value, Decimal):
        dec = value
    else:
        dec = Decimal(str(value))
    if places is not None:
        dec = dec.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return dec


def money(value) -> Decimal:
    return to_decimal(value, 2)


def quantity(value) -> Decimal:
    return to_decimal(value, 3)


def num(value, decimals: int = 2) -> str:
    if value is None:
        return "—"
    text = f"{float(value):,.{decimals}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def brl(value) -> str:
    if value is None:
        return "—"
    v = float(value)
    text = "R$ " + num(abs(v), 2)
    return f"− {text}" if v < 0 else text


def qty(value, unit: str | None = None, decimals: int | None = None) -> str:
    if value is None:
        return "—"
    if decimals is None:
        decimals = 0 if unit == "un" else (3 if unit == "kg" else 1)
    text = num(value, decimals)
    return f"{text} {unit}" if unit else text


def pct(value, decimals: int = 1) -> str:
    return "—" if value is None else f"{num(value, decimals)} %"


def date_br(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = value.astimezone(TZ) if value.tzinfo else value
        value = value.date()
    return value.strftime("%d/%m/%Y")


def datetime_br(value) -> str:
    if value is None:
        return "—"
    if value.tzinfo:
        value = value.astimezone(TZ)
    return value.strftime("%d/%m/%Y %H:%M")


def relative_date(value) -> str:
    """'hoje', 'ontem', 'há 3 dias', 'em 2 dias'."""
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = value.astimezone(TZ).date() if value.tzinfo else value.date()
    delta = (value - today()).days
    if delta == 0:
        return "hoje"
    if delta == -1:
        return "ontem"
    if delta == 1:
        return "amanhã"
    return f"há {-delta} dias" if delta < 0 else f"em {delta} dias"


def long_date(value: date | None = None) -> str:
    value = value or today()
    return f"{_WEEKDAYS[value.weekday()]}, {value.day} de {_MONTHS[value.month - 1]}"


def greeting() -> str:
    hour = now().hour
    if hour < 12:
        return "Bom dia"
    if hour < 18:
        return "Boa tarde"
    return "Boa noite"
