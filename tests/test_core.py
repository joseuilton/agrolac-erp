"""Unit tests that do not need a database."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.core import fmt
from app.core.errors import ValidationError
from app.core.labels import LABELS, label, tone
from app.core.validation import format_document, normalize_document, normalize_plate, validate
from app.schemas.master_data import CustomerIn
from app.services.finance_core import installment_dates, split_installments

ROOT = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------- formatting
def test_brl_formatting():
    assert fmt.brl(1234.5) == "R$ 1.234,50"
    assert fmt.brl(-10) == "− R$ 10,00"
    assert fmt.brl(None) == "—"


def test_quantity_formatting_by_unit():
    assert fmt.qty(12.5, "kg") == "12,500 kg"
    assert fmt.qty(1840, "L") == "1.840,0 L"
    assert fmt.qty(24, "un") == "24 un"


def test_money_rounding_half_up():
    assert fmt.money("2.345") == Decimal("2.35")
    assert fmt.quantity("1.0005") == Decimal("1.001")


# ----------------------------------------------------------------- installments
@pytest.mark.parametrize("total,n", [(100, 3), (1240, 2), (0.05, 2), (999.99, 12)])
def test_split_installments_sums_to_total(total, n):
    parts = split_installments(total, n)
    assert len(parts) == n
    assert sum(parts) == fmt.money(total)
    assert all(p >= 0 for p in parts)


@pytest.mark.parametrize("total,n", [(0.05, 12), (0.10, 12)])
def test_split_installments_rejects_parts_below_one_cent(total, n):
    with pytest.raises(ValidationError):
        split_installments(total, n)


def test_split_installments_never_negative():
    parts = split_installments(0.13, 12)
    assert all(p >= Decimal("0.01") for p in parts) and sum(parts) == Decimal("0.13")


def test_installment_dates_interval():
    dates = installment_dates(date(2026, 1, 10), 3, 30)
    assert dates == [date(2026, 1, 10), date(2026, 2, 9), date(2026, 3, 11)]


# ----------------------------------------------------------------- validation
def test_valid_cpf_and_cnpj_are_normalized():
    assert normalize_document("529.982.247-25") == "52998224725"
    assert normalize_document("11.222.333/0001-81") == "11222333000181"
    assert normalize_document("") is None


def test_invalid_document_raises():
    with pytest.raises(ValidationError):
        normalize_document("111.111.111-12")
    with pytest.raises(ValidationError):
        normalize_document("123")


def test_format_document():
    assert format_document("52998224725") == "529.982.247-25"


def test_plate_formats():
    assert normalize_plate("pex-1a23") == "PEX1A23"
    assert normalize_plate("ABC 1234") == "ABC1234"
    with pytest.raises(ValidationError):
        normalize_plate("AB1234")


def test_dto_errors_are_portuguese():
    with pytest.raises(ValidationError) as exc:
        validate(CustomerIn, {"type": "x", "name": "", "credit_limit": -1})
    msg = exc.value.message
    assert "Tipo: opção inválida" in msg
    assert "Nome: campo obrigatório" in msg
    assert "Limite de crédito: deve ser maior ou igual a 0" in msg


# ----------------------------------------------------------------- labels
def test_label_and_tone_lookup():
    assert label("sale.status", "invoiced") == "Faturada"
    assert tone("batch.status", "expired") == "danger"
    assert label("sale.status", None) == "—"


def test_every_check_constraint_value_has_a_label():
    """Every domain value allowed by a CHECK (... in (...)) must be translatable in the UI."""
    schema = (ROOT / "database/migrations/001_schema.sql").read_text()
    allowed = set()
    for group in re.findall(r"check \(\s*\w+ in \(([^)]*)\)", schema, flags=re.I):
        allowed.update(re.findall(r"'([^']+)'", group))
    allowed -= {"L", "kg", "un"} - set(LABELS["product.unit"])  # units are labelled too
    labelled = {v for domain in LABELS.values() for v in domain}
    missing = sorted(allowed - labelled)
    assert not missing, f"values without a Portuguese label: {missing}"


# ----------------------------------------------------------------- SQL
@pytest.mark.parametrize(
    "path",
    sorted((ROOT / "database/migrations").glob("*.sql")) + sorted((ROOT / "database/seeds").glob("*.sql")),
    ids=lambda p: p.name,
)
def test_sql_files_parse(path):
    pglast = pytest.importorskip("pglast")
    assert pglast.parse_sql(path.read_text())
