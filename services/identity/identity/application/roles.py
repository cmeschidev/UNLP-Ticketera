"""Persistencia de los cambios de roles que devuelve el agregado `Usuario`."""

from identity.domain.repositories import UnitOfWork
from identity.domain.usuario import CambioRol


def aplicar_cambios_de_roles(uow: UnitOfWork, usuario_id: str, cambios: list[CambioRol]) -> bool:
    """Aplica cada cambio de forma condicional y registra su evento solo si cambió una fila.

    Devuelve si se aplicó el primero, que es el rol pedido; los demás son el `customer` que se quita
    o se devuelve por la exclusión de roles de negocio.
    """
    aplicados = []
    for cambio in cambios:
        if cambio.agregado:
            cambiado = uow.usuarios.agregar_rol(usuario_id, cambio.rol)
        else:
            cambiado = uow.usuarios.quitar_rol(usuario_id, cambio.rol)
        if cambiado:
            uow.outbox.registrar(cambio.evento)
        aplicados.append(cambiado)
    return bool(aplicados) and aplicados[0]
