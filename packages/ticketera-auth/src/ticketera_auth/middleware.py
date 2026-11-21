"""`JwtAuthenticator`: el mecanismo de autenticación de `RequestLogMiddleware`."""

from functools import lru_cache

from ticketera_logging import AuthResult, get_logger

from ticketera_auth.config import AuthConfig, get_auth_config
from ticketera_auth.keys import JwksKeyProvider, KeyProvider
from ticketera_auth.principal import Principal
from ticketera_auth.validation import Rejection, RejectionReason, TokenValidator, extract_token

log = get_logger("ticketera_auth")

_DETAILS = {
    RejectionReason.EXPIRED: "Token vencido",
    RejectionReason.INVALID: "Credenciales inválidas",
    RejectionReason.KEYS_UNAVAILABLE: "Servicio de identidad no disponible",
}


@lru_cache(maxsize=1)
def default_validator() -> TokenValidator:
    """Validador del proceso, con un único caché de claves para la API y las páginas."""
    config = get_auth_config()
    return TokenValidator(JwksKeyProvider.from_config(config), issuer=config.issuer)


def build_validator(config: AuthConfig | None = None, key_provider: KeyProvider | None = None) -> TokenValidator:
    if config is None and key_provider is None:
        return default_validator()
    config = config or get_auth_config()
    return TokenValidator(key_provider or JwksKeyProvider.from_config(config), issuer=config.issuer)


class JwtAuthenticator:
    """Autentica con el access token del header `Authorization` o de la cookie `access_token`.

    - Sin token: anónimo.
    - Token válido: autenticado, con el `Principal` adjunto (lo leen las dependencias FastAPI).
    - Token vencido o inválido: rechazo 401. Sin claves de identity: rechazo 503.

    Sin argumentos usa la configuración de las variables `AUTH_*` y el caché de claves del
    proceso. En los tests: `JwtAuthenticator(key_provider=StaticKeyProvider(...))`.
    """

    def __init__(self, config: AuthConfig | None = None, *, key_provider: KeyProvider | None = None) -> None:
        self.validator = build_validator(config, key_provider)

    async def __call__(self, headers: dict[str, str]) -> AuthResult:
        extracted = extract_token(headers)
        if extracted is None:
            return AuthResult.anonymous()
        if isinstance(extracted, Rejection):
            return self._reject(extracted.reason, source="header")

        result = await self.validator.validate(extracted.token, extracted.source)
        if isinstance(result, Principal):
            return AuthResult.authenticated(result.user_id, principal=result)
        return self._reject(result.reason, source=extracted.source.value)

    @staticmethod
    def _reject(reason: RejectionReason, *, source: str) -> AuthResult:
        log.warning("auth_rechazada", reason=reason.value, source=source)
        status_code = 503 if reason is RejectionReason.KEYS_UNAVAILABLE else 401
        return AuthResult.rejected(_DETAILS.get(reason, "Credenciales inválidas"), status_code=status_code)
