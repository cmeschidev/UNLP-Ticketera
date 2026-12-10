"""Autenticación y autorización con los JWT de identity, común a los microservicios."""

from ticketera_auth.config import AuthConfig, AuthConfigError, get_auth_config, load_config
from ticketera_auth.fastapi import (
    AUTH_RESPONSES,
    AuthErrorDetail,
    current_principal,
    current_user,
    optional_user,
    require_roles,
    require_service,
)
from ticketera_auth.keys import JwksKeyProvider, KeyNotFound, KeyProvider, KeysUnavailable, StaticKeyProvider
from ticketera_auth.middleware import JwtAuthenticator
from ticketera_auth.pages import (
    SESSION_PARAM,
    SESSION_REQUIRED,
    Allow,
    Forbidden,
    PageSession,
    Redirect,
    Unavailable,
    resolve_page_session,
)
from ticketera_auth.principal import Principal, PrincipalKind, TokenSource
from ticketera_auth.service_client import (
    ServiceAuth,
    ServiceClientConfig,
    ServiceTokenProvider,
    ServiceTokenUnavailable,
    load_service_client_config,
)
from ticketera_auth.validation import (
    ACCESS_TOKEN_COOKIE,
    ExtractedToken,
    Rejection,
    RejectionReason,
    TokenValidator,
    extract_token,
)

__all__ = [
    "ACCESS_TOKEN_COOKIE",
    "AUTH_RESPONSES",
    "SESSION_PARAM",
    "SESSION_REQUIRED",
    "Allow",
    "AuthConfig",
    "AuthConfigError",
    "AuthErrorDetail",
    "ExtractedToken",
    "Forbidden",
    "JwksKeyProvider",
    "JwtAuthenticator",
    "KeyNotFound",
    "KeyProvider",
    "KeysUnavailable",
    "PageSession",
    "Principal",
    "PrincipalKind",
    "Redirect",
    "Rejection",
    "RejectionReason",
    "ServiceAuth",
    "ServiceClientConfig",
    "ServiceTokenProvider",
    "ServiceTokenUnavailable",
    "StaticKeyProvider",
    "TokenSource",
    "TokenValidator",
    "Unavailable",
    "current_principal",
    "current_user",
    "extract_token",
    "get_auth_config",
    "load_config",
    "load_service_client_config",
    "optional_user",
    "require_roles",
    "require_service",
    "resolve_page_session",
]
