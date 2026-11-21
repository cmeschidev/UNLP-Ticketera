"""Autenticación y autorización con los JWT de identity, común a los microservicios."""

from ticketera_auth.config import AuthConfig, AuthConfigError, get_auth_config, load_config
from ticketera_auth.fastapi import AUTH_RESPONSES, AuthErrorDetail, current_user, optional_user, require_roles
from ticketera_auth.keys import JwksKeyProvider, KeyNotFound, KeyProvider, KeysUnavailable, StaticKeyProvider
from ticketera_auth.middleware import JwtAuthenticator
from ticketera_auth.pages import Allow, Forbidden, PageSession, Redirect, Unavailable, resolve_page_session
from ticketera_auth.principal import Principal, TokenSource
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
    "Redirect",
    "Rejection",
    "RejectionReason",
    "StaticKeyProvider",
    "TokenSource",
    "TokenValidator",
    "Unavailable",
    "current_user",
    "extract_token",
    "get_auth_config",
    "load_config",
    "optional_user",
    "require_roles",
    "resolve_page_session",
]
