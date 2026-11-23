"""DTOs de la API (Pydantic). Nunca exponen el hash de la contraseña."""

from datetime import datetime

from pydantic import BaseModel, Field

from identity.application.views import Pagina, UsuarioView


class ErrorOut(BaseModel):
    detail: str


class RegistroIn(BaseModel):
    email: str = Field(min_length=3, max_length=254, examples=["ana@example.com"])
    nombre: str = Field(min_length=1, max_length=100, examples=["Ana"])
    password: str = Field(min_length=8, max_length=128, examples=["secreta123"])


class LoginIn(BaseModel):
    email: str = Field(max_length=254, examples=["ana@example.com"])
    password: str = Field(max_length=1024, examples=["secreta123"])


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int


class UsuarioOut(BaseModel):
    id: str
    email: str
    nombre: str
    roles: list[str]
    activo: bool
    creado_en: datetime

    @classmethod
    def de(cls, view: UsuarioView) -> "UsuarioOut":
        return cls(**view.__dict__)


class PaginaUsuarios(BaseModel):
    items: list[UsuarioOut]
    page: int
    size: int
    total: int

    @classmethod
    def de(cls, pagina: Pagina) -> "PaginaUsuarios":
        return cls(
            items=[UsuarioOut.de(u) for u in pagina.items], page=pagina.page, size=pagina.size, total=pagina.total
        )


class Jwk(BaseModel):
    kty: str
    kid: str
    use: str
    alg: str
    n: str
    e: str


class JwksOut(BaseModel):
    keys: list[Jwk]


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool
    redis: bool
