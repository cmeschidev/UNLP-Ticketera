# Proposal

## Why

Identity cambia cosas importantes de la cuenta de una persona y no le avisa nada:
- quien se registra no recibe bienvenida;
- quien pidió un rol no se entera si se lo aprobaron;
- los admins no saben que tienen solicitudes esperando;
- quien pide recuperar la contraseña depende de una plantilla que hoy hay que crear a mano.

Con `etapa2-identity-notificaciones` (PR #232), identity ya expone lo necesario:
- los endpoints de contacto;
- los campos `origen` y `solicitud_id` en sus eventos;
- el evento `ContrasenaRestablecida`;
- el pedido del mail de recuperación.

Falta la parte de notificaciones, la segunda mitad de la spec `.scratch/notificaciones-identity/spec.md`.

## What Changes

- **Consumo de los streams de identity:** `identity.usuario` e `identity.solicitud_rol`, con el grupo `notifications`, creado desde `$`. No son de la Etapa III, así que se leen siempre.
- **Reglas nuevas para los eventos de identity:**
  - bienvenida al registrarse, solo con `origen=registro`;
  - aviso de contraseña restablecida;
  - aviso a cada admin activo por cada solicitud de rol nueva;
  - aviso de solicitud aprobada o rechazada a quien la pidió;
  - aviso de rol asignado o revocado directamente por un admin;
  - aviso de cuenta desactivada o reactivada.
  - No generan aviso:
    - los cambios de rol con `solicitud_id`, porque ya los cubre el aviso de aprobación;
    - la revocación de `customer`;
    - la cancelación de una solicitud;
    - los registros del sistema o sin `origen`.
- **Una regla puede generar cero o varios avisos.** La garantía pasa de "una notificación por evento" a "una por evento y destinatario". El aviso a los admins es el primer caso con varios destinatarios.
- **Ruta de contactos:** el cliente de contactos de identity pasa a `GET /api/v1/users/{user_id}/contact`. Suma `GET /api/v1/users/contacts?role=admin` para la lista de admins. **BREAKING** para el despliegue: necesita la versión de identity del PR #232.
- **Ocho plantillas nuevas del sistema,** solo email, sembradas por migración sin pisar lo editado: `bienvenida`, `recuperar-contrasena`, `contrasena-restablecida`, `solicitud-rol-nueva`, `solicitud-rol-aprobada`, `solicitud-rol-rechazada`, `rol-actualizado` y `cuenta-estado`.
- **Nombres legibles de los roles** en los avisos, por ejemplo `event_owner` → "organizador de eventos".

## Etapa y requisitos

Etapa II, alcance adicional: no figura en `docs/requerimientos.pdf`. Completa la integración de identity con notificaciones que pide la spec `.scratch/servicio-de-notificaciones/spec.md`, según la entrevista del 2026-12-13 recogida en `.scratch/notificaciones-identity/spec.md`.

## Capabilities

### New Capabilities
- `notifications/identity-notices`: qué avisos generan los eventos de identity, a quién van, cuáles no generan aviso y con qué datos.

### Modified Capabilities
- `notifications/event-notifications`: la idempotencia pasa a ser por evento y destinatario, y se consumen los dos streams de identity.
- `notifications/delivery`: el destinatario se resuelve con la ruta nueva de identity (`/api/v1/users/{user_id}/contact`).
- `notifications/templates`: la lista de plantillas del sistema precargadas suma las ocho de identity.

## Impact

- **notifications:**
  - dominio: reglas que devuelven una lista de avisos, las reglas de identity y la tabla de nombres de roles;
  - aplicación: el registro de un evento resuelve los destinatarios admins y el contacto de quien pide el rol;
  - infraestructura: el cliente de contactos con las rutas nuevas y la lista de admins;
  - migraciones: una cambia la restricción única de `notificacion` a `(event_id, plantilla, user_id)` y otra siembra las ocho plantillas;
  - configuración: la URL pública de catalog para el link a `/events`, con la variable `TICKETERA_CATALOG_UI_URL` que el compose ya le pasa.
- **identity:** sin cambios, pero tiene que estar desplegada la versión del PR #232. Con un identity anterior, la consulta de contacto da 404 y los envíos por evento quedan `fallida` con `destinatario_inexistente`.
- **Compose:** sin cambios. El cliente `notifications` ya tiene `identity:contact_reader` y el cliente `identity` ya tiene `notifications:send`.
- **Documentación:** README de notifications y un paso nuevo en el README raíz para verificar los avisos. El paso 22 de #232, que pide crear la plantilla a mano, se ajusta al integrar las dos ramas en `dev`.
- **Plan de rollback:** revertir el commit y bajar las dos migraciones.
  - El `downgrade` de las plantillas borra solo las que siguen siendo del sistema en la versión 1.
  - El de la restricción vuelve a `(event_id, plantilla)`, y falla si ya hay avisos a varios admins del mismo evento. En ese caso hay que borrar antes esas filas, o mantener la restricción nueva.
  - Sin este change, identity sigue funcionando: el mail de recuperación falla con 422 de notificaciones y el pedido responde igual.
