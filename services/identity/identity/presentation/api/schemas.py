"""DTOs de la API (Pydantic). Nunca exponen el hash de la contraseña."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from identity.application import solicitudes as sol
from identity.application.views import ContactoView, Pagina, UsuarioView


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


class SolicitudIn(BaseModel):
    """Los datos del usuario que validó el servicio no se envían: solo un resumen y un link."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=36)
    rol: str = Field(min_length=1, max_length=64, examples=["event_owner"])
    resumen: str = Field(min_length=1, max_length=500, examples=["Datos fiscales completos y validados"])
    link: str = Field(min_length=1, max_length=2048, examples=["http://localhost:3002/admin/owners/7"])
    referencia: str | None = Field(
        default=None, min_length=1, max_length=100, description="Id del trámite en el servicio, sin datos personales"
    )


class SolicitudOut(BaseModel):
    id: str
    user_id: str
    rol: str
    servicio: str
    resumen: str
    link: str
    referencia: str | None
    estado: str
    creada_en: datetime
    actualizada_en: datetime
    decidida_en: datetime | None

    @classmethod
    def de(cls, view: "sol.SolicitudView"):
        return cls(**view.__dict__)


class SolicitudAdminOut(SolicitudOut):
    email: str
    nombre: str
    decidida_por: str | None
    puede_decidir: bool


class PaginaSolicitudes(BaseModel):
    items: list[SolicitudOut]
    page: int
    size: int
    total: int

    @classmethod
    def de(cls, p: "sol.PaginaSolicitudes"):
        return cls(items=[SolicitudOut.de(s) for s in p.items], page=p.page, size=p.size, total=p.total)


class PaginaSolicitudesAdmin(BaseModel):
    items: list[SolicitudAdminOut]
    page: int
    size: int
    total: int

    @classmethod
    def de(cls, p: "sol.PaginaSolicitudes"):
        return cls(items=[SolicitudAdminOut.de(s) for s in p.items], page=p.page, size=p.size, total=p.total)


class YaDecididaOut(ErrorOut):
    estado: str = Field(examples=["rechazada"])


class QuitarRolIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=36)
    rol: str = Field(min_length=1, max_length=64, examples=["event_owner"])


class RolQuitadoOut(BaseModel):
    user_id: str
    rol: str
    revocado: bool = Field(description="`false` si el usuario no tenía el rol")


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


class ContactoOut(BaseModel):
    """Contacto de una persona para otro servicio (notificaciones)."""

    user_id: str
    email: str = Field(examples=["ana@example.com"])
    nombre: str = Field(examples=["Ana"])
    registro_pendiente: bool = Field(description="`true` solo para usuarios provisionales (todavía no existen)")

    @classmethod
    def de(cls, view: ContactoView) -> "ContactoOut":
        return cls(**view.__dict__)


class RecuperacionIn(BaseModel):
    email: str = Field(max_length=254, examples=["ana@example.com"])


class RecuperacionOut(BaseModel):
    detail: str


class RestablecimientoIn(BaseModel):
    token: str = Field(max_length=512)
    password: str = Field(max_length=1024, examples=["nueva-clave-1"])
