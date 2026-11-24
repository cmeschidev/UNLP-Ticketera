# Proposal

## Why

Identity ya permite que catalog pida la aprobación del rol `event_owner`
(`etapa1-identity-solicitudes-roles`), pero nadie la pide: un usuario no tiene cómo solicitarlo y el
administrador tiene que asignarlo a mano. Falta el lado de catalog para cerrar el flujo.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre el camino por el que un cliente llega a ser event
owner, quien diseña y publica eventos.

## What Changes

- **Trámite de event owner:** un usuario con sesión y sin el rol lo pide en catalog. Catalog guarda el
  trámite y le pide a identity que se apruebe, con su token de servicio. Hay un solo trámite en curso por
  usuario; después de un rechazo puede pedirlo otra vez.
- **Condiciones de catalog:** antes de crear el trámite se evalúan las condiciones del rol, que son un punto
  de extensión. Este change no define ninguna ni guarda datos del usuario: las condiciones y los datos (por
  ejemplo, fiscales) los define catalog en su propio change, sin tocar la integración.
- **Entrega a identity** con reintentos: si identity no responde, el trámite queda guardado y se envía después.
- **Decisión:** catalog se entera por los eventos de `identity:events:solicitud_rol` y, si perdió alguno,
  consultando la solicitud.
- **Interfaz:** `/owner/application` para pedir el rol y ver el estado; `/admin/owner-applications/{id}`,
  destino del link de la solicitud, para quien la decide; y un link en el encabezado de `/events`.
- **API:** pedir y consultar el trámite propio, y ver uno como administrador.

Fuera de este change: las condiciones y sus datos, retirar un trámite en curso, la baja del rol desde catalog
(identity ya la admite) y los avisos por email.

## Capabilities

### New Capabilities
- `catalog/event-owner-application`: pedido del rol `event_owner` por un usuario, su entrega a identity, su
  estado según la decisión y su consulta por el usuario y los administradores.

### Modified Capabilities
- Ninguna. El encabezado de `catalog/event-catalog` admite links propios que no sean de sesión, y
  `identity/role-requests` ya tiene el contrato que se consume.

## Impact

- **Código:** solo `services/catalog/` (dominio, aplicación, persistencia con una migración, cliente de
  identity, consumidor de eventos, API y páginas) y sus tests.
- **APIs:** nuevas `/api/v1/owner/application` y `/api/v1/admin/owner-applications/{id}`. Consume
  `/api/v1/role-requests` de identity.
- **Eventos:** consume `identity:events:solicitud_rol` con un grupo propio. No publica ninguno.
- **Datos:** dos tablas nuevas en el schema `catalog`. Sin cambios en las existentes.
- **Dependencias:** `httpx`, `tenacity` y `pybreaker`, ya usadas por sales y notifications.
- **Infraestructura:** en `docker-compose.yml`, catalog suma sus credenciales de servicio y la URL de
  identity. El cliente de servicio ya está habilitado para `event_owner`.
- **Orden:** necesita `etapa1-identity-solicitudes-roles` (PR #87) en `dev`. Convive con
  `etapa1-catalog-gestion-eventos`, en curso: comparten `container.py`, `errors.py`, `app.py` y la cadena de
  migraciones.

## Rollback

- Revertir los commits y bajar la migración, que solo elimina las dos tablas. Los roles ya asignados se
  conservan, porque son de identity, y las solicitudes pendientes se pueden decidir o rechazar ahí.
- Para deshabilitarlo sin revertir, quitar `event_owner` de `SERVICE_CLIENT_CATALOG_MANAGED_ROLES`: los
  trámites nuevos quedan sin enviar hasta que se vuelva a habilitar.
