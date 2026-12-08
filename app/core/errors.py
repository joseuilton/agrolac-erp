"""Application exceptions.

Messages are shown to the end user, so they are written in Portuguese.
"""


class AppError(Exception):
    """Base class for every expected (handled) application error."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ValidationError(AppError):
    """Invalid input data (field level)."""

    def __init__(self, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.fields = fields or {}


class BusinessRuleError(AppError):
    """A business rule (RNxx) was violated."""

    def __init__(self, rule: str, message: str):
        super().__init__(message)
        self.rule = rule


class PermissionDenied(AppError):
    def __init__(self, message: str = "Seu perfil não permite esta ação."):
        super().__init__(message)


class NotFound(AppError):
    def __init__(self, message: str = "Registro não encontrado."):
        super().__init__(message)
