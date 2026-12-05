"""Value objects: `Email`, `Rol` y la política de contraseña."""

import re
from dataclasses import dataclass

import email_validator
from email_validator import EmailNotValidError, validate_email

from identity.domain.errors import EmailInvalido, PasswordInvalida, RolInvalido

ADMIN = "admin"
EVENT_OWNER = "event_owner"
CUSTOMER = "customer"
ROLES_NEGOCIO = frozenset({ADMIN, EVENT_OWNER, CUSTOMER})
# Las cuentas del admin inicial y demo usan `@ticketera.local`. email-validator rechaza los
# dominios de uso especial y documenta esta lista como configurable por la aplicación.
if "local" in email_validator.SPECIAL_USE_DOMAIN_NAMES:
    email_validator.SPECIAL_USE_DOMAIN_NAMES.remove("local")

ROL_MAX = 64
_ROL_SERVICIO = re.compile(r"^[a-z0-9_]+:[a-z0-9_]+$")

PASSWORD_MIN = 8
PASSWORD_MAX = 128


@dataclass(frozen=True)
class Email:
    """Email normalizado: sin espacios al principio ni al final y en minúsculas."""

    valor: str

    @classmethod
    def crear(cls, raw: str) -> "Email":
        normalizado = (raw or "").strip().lower()
        if not normalizado or len(normalizado) > 254:
            raise EmailInvalido()
        try:
            validate_email(normalizado, check_deliverability=False)
        except EmailNotValidError:
            raise EmailInvalido() from None
        return cls(normalizado)

    def __str__(self) -> str:
        return self.valor


@dataclass(frozen=True, order=True)
class Rol:
    """Un rol de negocio (`admin`, `event_owner`, `customer`) o un permiso `<servicio>:<rol>`."""

    valor: str

    @classmethod
    def crear(cls, raw: str) -> "Rol":
        if raw in ROLES_NEGOCIO or (len(raw or "") <= ROL_MAX and _ROL_SERVICIO.fullmatch(raw or "")):
            return cls(raw)
        raise RolInvalido(
            "El rol debe ser admin, event_owner, customer o <servicio>:<rol>"
            f" (minúsculas, dígitos y guion bajo, hasta {ROL_MAX} caracteres)"
        )

    def __str__(self) -> str:
        return self.valor


def validar_password(password: str) -> None:
    """La contraseña debe tener entre 8 y 128 caracteres."""
    if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise PasswordInvalida(f"La contraseña debe tener entre {PASSWORD_MIN} y {PASSWORD_MAX} caracteres")
