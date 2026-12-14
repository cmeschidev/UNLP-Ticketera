"""Contactos para otros servicios (notificaciones): el email no viaja en los eventos."""

from collections.abc import Sequence

from identity.application.errors import NoEncontrado
from identity.application.use_cases import _CasoDeUso
from identity.application.views import ContactoView


class ConsultarContacto(_CasoDeUso):
    """El contacto de cualquier cuenta que exista, activa o no: notificaciones también le avisa a
    una cuenta que se desactivó."""

    def __call__(self, usuario_id: str) -> ContactoView:
        with self.deps.uow() as uow:
            usuario = uow.usuarios.por_id(usuario_id)
        if usuario is None:
            raise NoEncontrado("No existe el usuario")
        return ContactoView.de(usuario)


class ListarContactosAdmin(_CasoDeUso):
    """Las cuentas activas con `admin` o `identity:admin`, las que deciden las solicitudes de roles."""

    def __call__(self) -> Sequence[ContactoView]:
        with self.deps.uow() as uow:
            return [ContactoView.de(u) for u in uow.usuarios.contactos_admin()]
