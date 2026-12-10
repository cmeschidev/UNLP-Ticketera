# Proposal

## Why

Hoy una persona solo llega a ser event owner si un administrador la busca en identity y le asigna el
rol a mano: nadie queda a la espera de una aprobación ni el administrador ve quiénes esperan. El mismo
problema va a aparecer con cualquier rol futuro. Además, solo `admin` puede asignar roles y la interfaz
permite asignar dos fijos. Surge de `.scratch/solicitudes-de-roles/spec.md`.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre la gestión de los tres tipos de usuario por los
administradores y, del lado de identity, el camino por el que un cliente pasa a ser event owner.

## What Changes

- **Solicitudes de roles:** un servicio, con su token de servicio, le pide a identity que se apruebe un
  rol para un usuario que cumplió las condiciones que ese servicio validó. Identity guarda solo un
  resumen, un link al detalle y una referencia; no conoce las condiciones ni copia los datos.
- **Estados** `pendiente`, `aprobada`, `rechazada` y `cancelada`, sin motivos de decisión. Una sola
  pendiente por usuario y rol; un reenvío la actualiza.
- **Baja por el servicio:** el servicio puede quitar un rol que tiene habilitado, en el momento y sin
  aprobación, por ejemplo si el usuario dejó de cumplir las condiciones.
- **Habilitación rol por rol:** cada cliente de servicio declara en su configuración qué roles puede
  pedir y quitar. Ninguno puede con `admin`. En compose, catalog queda habilitado para `event_owner`.
- **Decisión:** API y página `/admin/solicitudes` para aprobar y rechazar. Aprobar asigna el rol en la
  misma transacción.
- **Cruces:** asignar un rol directamente cierra como `aprobada` la pendiente de ese rol; desactivar una
  cuenta rechaza sus pendientes.
- **Avisos al servicio:** eventos `SolicitudRolCreada`, `SolicitudRolAprobada`, `SolicitudRolRechazada` y
  `SolicitudRolCancelada`, y consulta de las solicitudes propias.
- **`identity:admin`** puede ver usuarios y solicitudes, y asignar, quitar, aprobar y rechazar roles
  comunes. `admin` y cualquier `<servicio>:admin` quedan solo para `admin`, igual que modificar cuentas
  de administradores y desactivar o reactivar cuentas.
- **Interfaz de usuarios:** `/admin/usuarios` suma un popup para asignar cualquier rol válido, un botón
  para quitar cada rol, según lo que el actor puede hacer, y un link con la cantidad de pendientes.

## Capabilities

### New Capabilities
- `identity/role-requests`: solicitudes de roles creadas por servicios, su ciclo de vida, la decisión de
  los administradores, la baja de roles por el servicio, los eventos y las consultas.

### Modified Capabilities
- `identity/role-management`: quién puede asignar y quitar cada rol (`identity:admin` con límites), cierre
  de la solicitud pendiente al asignar, y administración de roles en la interfaz.
- `identity/user-accounts`: `identity:admin` consulta usuarios; desactivar una cuenta rechaza sus
  solicitudes pendientes.
- `identity/service-clients`: roles que cada cliente puede pedir y quitar, por configuración.

## Impact

- **Código:** solo `services/identity/` (dominio, aplicación, persistencia con una migración, API y
  páginas) y sus tests.
- **APIs:** nuevas `/api/v1/role-requests` y `/api/v1/role-revocations` (servicios) y `/api/v1/admin/role-requests` (administradores).
  `GET /api/v1/users`, `GET /api/v1/users/{id}` y `PUT`/`DELETE` de roles aceptan además
  `identity:admin`; sus contratos no cambian para `admin`.
- **Eventos:** un stream nuevo, `identity:events:solicitud_rol`. `RolAsignado` no cambia. `RolRevocado` conserva su
  versión, y `revocado_por` puede ser un servicio (`svc:<client_id>`).
- **Datos:** tabla nueva `solicitud_rol`. Sin cambios en las existentes.
- **Infraestructura:** `docker-compose.yml` y `.env.example`: rol `identity:role_manager` y roles
  administrados del cliente catalog.
- **Otros servicios:** ninguno cambia. Para cerrar el flujo de `event_owner` hace falta un change de
  catalog (condiciones, datos, página de detalle y reacción al evento), fuera de este.

## Rollback

- Revertir los commits y bajar la migración, que solo elimina `solicitud_rol`. Se pierde el historial de
  solicitudes; los roles ya asignados se conservan.
- Quitar al cliente catalog sus roles administrados deshabilita las solicitudes y las bajas sin revertir
  código.
- Los `identity:admin` existentes vuelven a no tener permisos de escritura.
