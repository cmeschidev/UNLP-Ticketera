# Proposal

## Why

Identity cambia la cuenta de una persona (alta, roles, estado, solicitudes) sin avisarle nada.
Notificaciones ya sabe mandar mails y ya tiene el cliente del endpoint de contacto, pero identity no
expone ese endpoint, no deja ver quiénes son los admins y sus eventos no distinguen un alta del
sistema de un registro, ni un rol aprobado de uno asignado a mano. Además, quien se olvida la
contraseña no tiene cómo recuperarla.

Es la primera de las dos partes de `.scratch/notificaciones-identity/spec.md` (grill-me del
2026-12-13). La segunda, `etapa2-notifications-avisos-identity`, consume los eventos y define las
plantillas.

## What Changes

- **Contactos para servicios:** `GET /api/v1/users/{user_id}/contact` y
  `GET /api/v1/users/contacts?role=admin`, solo para tokens de servicio con `identity:contact_reader`.
  El primero devuelve `{user_id, email, nombre, registro_pendiente}` de cualquier cuenta que exista.
  El segundo lista las cuentas activas con `admin` o `identity:admin`.
- **Campos aditivos en eventos v1:**
  - `origen` (`registro` | `sistema`) en `UsuarioRegistrado`;
  - `solicitud_id` en `RolAsignado` y `RolRevocado` cuando el cambio cierra una solicitud.
- **Evento nuevo `ContrasenaRestablecida` v1** en `identity.usuario`, con solo el `user_id`.
- **Recuperación de contraseña:**
  - `POST /api/v1/auth/password-reset` responde siempre 202 y manda, por el envío directo de
    notificaciones, un link de un solo uso que vence en 30 minutos;
  - `POST /api/v1/auth/password-reset/confirm` cambia la contraseña, revoca todas las sesiones y
    publica el evento;
  - límites de 10 pedidos por minuto por IP (429) y, por email, uno cada 60 s y cinco por hora (202
    sin mandar nada);
  - páginas: el link "¿Olvidaste tu contraseña?" en el login, el pedido del link y `/restablecer`.
- **Notificaciones como dependencia de identity:** identity llama a `POST /api/v1/envios` con un
  token de servicio propio. Si no responde, anula el token de recuperación y responde lo mismo.

## Etapa y requisitos

Etapa II, alcance adicional: no figura en `docs/requerimientos.pdf`. Complementa la autenticación de
la Etapa I (cuentas, sesiones y roles) sin cambiar ningún requisito.

## Capabilities

### New Capabilities

- `identity/password-recovery`: pedido del link, token de un solo uso, límites, envío por
  notificaciones, restablecimiento con revocación de sesiones y páginas.
- `identity/user-contacts`: contacto de un usuario y contactos de los admins para tokens de servicio.

### Modified Capabilities

- `identity/role-management`: `origen` en `UsuarioRegistrado`, `solicitud_id` en `RolAsignado` y
  `RolRevocado`, y `ContrasenaRestablecida` en el stream de usuarios.
- `identity/role-requests`: la aprobación publica los eventos de roles con el `solicitud_id`.

## Impact

- **Código de identity:**
  - dominio: eventos, token de recuperación y su repositorio;
  - aplicación: casos de uso de contactos y de recuperación, y puertos del limitador y de
    notificaciones;
  - infraestructura: tabla, migración, limitador en Redis y cliente HTTP de notificaciones;
  - presentación: endpoints y dos páginas, más el link en el login.
- **Dependencias:** `httpx` explícito en identity.
- **Configuración:** `NOTIFICATIONS_URL` (por defecto `http://notifications:8005` en el compose). El
  token de servicio sale del cliente `identity`, que ya tiene `notifications:send` en el compose.
- **Contrato con notificaciones:** la ruta del contacto cambia de `/api/v1/usuarios/{id}/contacto`,
  que notificaciones espera hoy, a `/api/v1/users/{id}/contact`. El cliente de notificaciones se
  ajusta en `etapa2-notifications-avisos-identity`. Hasta entonces, los envíos por evento siguen
  pendientes y se reintentan, como hoy.
- **Consumidores de eventos:** los campos nuevos son aditivos y los eventos siguen en v1.
- **Rollback:**
  - revertir el commit y bajar la migración, que borra la tabla de tokens de recuperación;
  - los eventos ya publicados con campos nuevos siguen siendo v1 válidos;
  - los links enviados dejan de funcionar.
