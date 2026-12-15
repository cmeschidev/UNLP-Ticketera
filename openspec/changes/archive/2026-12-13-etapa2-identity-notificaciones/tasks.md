# Tasks

Todo el código es de `services/identity`, salvo `docker-compose.yml` y el `README.md` raíz. Cada tarea
incluye sus tests: unitarios con los fakes de `tests/unit/fakes.py` y de integración contra
PostgreSQL y Redis en `tests/integration/`.

## 1. Dominio

- [x] 1.1 `domain/events.py`:
  - `origen` en `usuario_registrado`;
  - `solicitud_id` opcional en `rol_asignado` y `rol_revocado`, solo si no es `None`;
  - constante y fábrica de `ContrasenaRestablecida` con solo `user_id`;
  - tests de los payloads.
- [x] 1.2 `domain/usuario.py`:
  - `registrar` con `origen` (`registro` por defecto);
  - `asignar_rol` con `solicitud_id` opcional, que pasa a los dos cambios;
  - `restablecer_password(hash, ahora)`, que devuelve el evento;
  - tests en `test_domain_usuario.py`.
- [x] 1.3 Token de recuperación:
  - generación y hash, con vencimiento de 30 minutos;
  - `TokenRecuperacionRepository` en `domain/repositories.py` y en el `UnitOfWork`;
  - `UsuarioRepository.cambiar_password` y `UsuarioRepository.contactos_admin`;
  - fakes y tests de dominio.

## 2. Aplicación

- [x] 2.1 `AsignarRol` busca la solicitud pendiente antes de asignar y pasa su id. `AprobarSolicitud`
  pasa el `solicitud_id`. `_AsegurarUsuario` registra con `origen=sistema`. Tests en
  `test_app_cuentas_y_roles.py`, `test_app_solicitudes.py` y `test_app_arranque.py`: eventos con y sin
  `solicitud_id`, `customer` revocado con `solicitud_id`, y `origen` del registro y de las semillas.
- [x] 2.2 Casos de uso `ConsultarContacto` y `ListarContactosAdmin`, con tests: cuenta activa,
  desactivada e inexistente; admins activos con `admin` o `identity:admin`, sin repetidos ni
  desactivados.
- [x] 2.3 Puertos:
  - `RateLimiter` suma `registrar_pedido_recuperacion`, `reservar_envio_recuperacion` y
    `liberar_envio_recuperacion`;
  - puerto `Notificador` con `enviar_recuperacion` y el error `NotificacionesNoDisponibles`;
  - fakes de los dos.
- [x] 2.4 `SolicitarRecuperacion` (design D4), con tests:
  - mismo resultado para cuenta activa, desactivada, inexistente y email mal formado;
  - token nuevo que anula el anterior;
  - límite por IP (`LimiteExcedido`) y límite por email silencioso;
  - limitador no disponible;
  - falla de notificaciones: token anulado, envío liberado y log sin token ni email;
  - el link no aparece en los logs.
- [x] 2.5 `RestablecerContrasena` (design D6), con tests:
  - contraseña cambiada, sesiones revocadas y evento registrado;
  - token usado, vencido o inexistente;
  - contraseña inválida sin consumir el token;
  - cuenta desactivada después del pedido.

## 3. Infraestructura

- [x] 3.1 `TokenRecuperacionRow` y migración de Alembic de `token_recuperacion` (design D3), con
  downgrade. Ida y vuelta en `test_migrations.py`.
- [x] 3.2 Repositorios SQL:
  - upsert del token, consumo atómico con `UPDATE ... RETURNING` y anulación por hash;
  - `cambiar_password` y `contactos_admin`;
  - limpieza de tokens viejos en el ciclo diario del relay.

  Tests en `test_repositories.py`, incluida una prueba de dos consumos concurrentes del mismo token.
- [x] 3.3 `RedisRateLimiter`: claves `password-reset` (design D4), con `SET NX` y la cuenta horaria
  deshecha al pasar el límite. Tests en `test_redis.py`: dos reservas concurrentes del mismo email,
  la liberación y el límite por IP.
- [x] 3.4 `NotificacionesHttp` (design D5):
  - `httpx` explícito en `pyproject.toml` (`uv add httpx` en el paquete);
  - token firmado con el cliente `identity`;
  - un reintento con la misma `Idempotency-Key` ante timeout, error de red o 5xx, y ninguno ante un
    4xx;
  - tests con `httpx.MockTransport`.
- [x] 3.5 `settings.py` y `container.py`: `NOTIFICATIONS_URL` y el armado del notificador. Tests en
  `test_settings_clientes.py` o uno nuevo de settings.

## 4. Presentación

- [x] 4.1 `GET /api/v1/users/contacts?role=admin` (declarado antes de `/{usuario_id}`) y
  `GET /api/v1/users/{user_id}/contact`, con `require_service("identity:contact_reader")`, `ContactoOut`
  y respuestas documentadas. Tests en `test_api_users.py`: 200, 401, 403 con token de usuario y de
  servicio sin rol, 404 y 422.
- [x] 4.2 `POST /api/v1/auth/password-reset` (202 o 429 con `Retry-After`),
  `POST /api/v1/auth/password-reset/confirm` (204, 400 o 422) y el formulario
  `POST /api/v1/auth/password-reset/form` (303 con verificación de origen). Tests en
  `test_api_auth.py`, con el notificador falso inyectado en el container: cuerpos idénticos, pedido
  recibido por notificaciones, confirmaciones concurrentes y refresh revocado después del
  restablecimiento.
- [x] 4.3 Páginas:
  - el link "¿Olvidaste tu contraseña?" y el aviso `restablecida=1` en el login;
  - `/recuperar`, con los mensajes de enviado y de límite;
  - `/restablecer`, con la confirmación distinta, el token inválido con link a `/recuperar` y la
    redirección;
  - tests en `test_pages.py`.
- [x] 4.4 OpenAPI: los endpoints nuevos con summary, tags y errores. Test en `test_openapi.py`.

## 5. Compose, documentación y verificación

- [x] 5.1 `docker-compose.yml`: `NOTIFICATIONS_URL` en identity con valor por defecto. README de identity
  (endpoints, eventos, variables y límites) y `README.md` raíz (paso a paso de la recuperación).
- [x] 5.2 Suite completa de identity, `ruff check`, `ruff format --check` y
  `openspec validate etapa2-identity-notificaciones --strict`.
- [x] 5.3 Verificación con Docker desde un clon limpio (`docker compose up --build`):
  - el contacto y los contactos de admins responden con un token del cliente `notifications`;
  - `UsuarioRegistrado` de un registro tiene `origen` `registro`, y los de las semillas `sistema`;
  - aprobar una solicitud publica los eventos de roles con `solicitud_id`;
  - con la plantilla `recuperar-contrasena` creada a mano por la API de plantillas de notificaciones,
    "¿Olvidaste tu contraseña?" deja el link en Mailpit, el link restablece la contraseña, la sesión
    vieja ya no renueva y se publica `ContrasenaRestablecida`;
  - con notificaciones detenido, el pedido responde igual y no deja un token vigente.

## Workflow follow-up

- Archivar el change con su entrada en `docs/bitacora.md`.
- Proponer `etapa2-notifications-avisos-identity`: reglas, ocho plantillas y la ruta nueva del contacto
  (`/api/v1/users/{user_id}/contact`).
