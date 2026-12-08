"""Input validation helpers (convention C2) and common business validations."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from app.core import settings
from app.core.auth import current_user
from app.core.errors import BusinessRuleError, ValidationError
from app.core.fmt import date_br, today

M = TypeVar("M", bound=BaseModel)

_MESSAGES = {
    "missing": "campo obrigatório",
    "string_type": "campo obrigatório",
    "int_type": "campo obrigatório",
    "decimal_type": "campo obrigatório",
    "date_type": "campo obrigatório",
    "list_type": "lista inválida",
    "string_too_short": "deve ter ao menos {min_length} caractere(s)",
    "string_too_long": "texto muito longo",
    "greater_than": "deve ser maior que {gt}",
    "greater_than_equal": "deve ser maior ou igual a {ge}",
    "less_than": "deve ser menor que {lt}",
    "less_than_equal": "deve ser menor ou igual a {le}",
    "decimal_parsing": "número inválido",
    "float_parsing": "número inválido",
    "int_parsing": "número inteiro inválido",
    "date_parsing": "data inválida",
    "date_from_datetime_parsing": "data inválida",
    "literal_error": "opção inválida",
    "enum": "opção inválida",
    "too_short": "informe ao menos {min_length} item(ns)",
    "decimal_max_places": "casas decimais demais",
}


def validate(model: type[M], data: dict[str, Any] | M) -> M:
    """Build a pydantic DTO, translating errors to a Portuguese ValidationError.

    Field titles (``Field(title="Litros")``) are used as labels in the messages.
    """
    if isinstance(data, model):
        return data
    try:
        return model.model_validate(data)
    except PydanticValidationError as exc:
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc = [str(p) for p in err["loc"]]
            name = loc[0] if loc else "__root__"
            field = model.model_fields.get(name)
            if not loc:  # model-level validator (cross-field rule): message only
                label = ""
            else:
                label = field.title if field and field.title else name.replace("_", " ").capitalize()
            if len(loc) > 1:
                label = f"{label} (linha {int(loc[1]) + 1})" if loc[1].isdigit() else label
            if err["type"] == "value_error":
                msg = str(err.get("ctx", {}).get("error", err["msg"]))
            else:
                template = _MESSAGES.get(err["type"], "valor inválido")
                try:
                    msg = template.format(**err.get("ctx", {}))
                except (KeyError, IndexError):
                    msg = template
            fields[".".join(loc) or "__root__"] = f"{label}: {msg}" if label else msg
        raise ValidationError("Verifique os campos: " + "; ".join(fields.values()), fields) from None


def check_operation_date(value: date, allow_future_days: int = 0, label: str = "Data") -> None:
    """RN35: no future dates; no more than N days back (admin is exempt)."""
    if value is None:
        raise ValidationError(f"{label}: campo obrigatório")
    limit_future = today() + timedelta(days=allow_future_days)
    if value > limit_future:
        raise BusinessRuleError("RN35", f"{label} não pode ser futura ({date_br(value)}).")
    user = current_user()
    if user is not None and user.role == "admin":
        return
    max_days = settings.get_int("operation.max_backdate_days", 30)
    if value < today() - timedelta(days=max_days):
        raise BusinessRuleError(
            "RN35",
            f"{label} {date_br(value)} é anterior ao limite de {max_days} dias para lançamentos retroativos.",
        )


def only_digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def normalize_document(value: str | None) -> str | None:
    """RN05: CPF (11) or CNPJ (14) with valid check digits. Returns digits or None."""
    digits = only_digits(value)
    if not digits:
        return None
    from validate_docbr import CNPJ, CPF

    if len(digits) == 11:
        if not CPF().validate(digits):
            raise ValidationError("CPF inválido: confira os dígitos.", {"document": "CPF inválido"})
    elif len(digits) == 14:
        if not CNPJ().validate(digits):
            raise ValidationError("CNPJ inválido: confira os dígitos.", {"document": "CNPJ inválido"})
    else:
        raise ValidationError("Documento deve ser um CPF (11 dígitos) ou CNPJ (14 dígitos).")
    return digits


def normalize_cpf(value: str | None) -> str:
    digits = normalize_document(value)
    if digits is None or len(digits) != 11:
        raise ValidationError("CPF obrigatório e válido.", {"tax_id": "CPF inválido"})
    return digits


_PLATE = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")


def normalize_plate(value: str) -> str:
    plate = re.sub(r"[^A-Za-z0-9]", "", value or "").upper()
    if not _PLATE.match(plate):
        raise ValidationError("Placa inválida. Use o formato AAA9999 ou Mercosul AAA9A99.")
    return plate


def format_document(digits: str | None) -> str:
    if not digits:
        return ""
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return digits
