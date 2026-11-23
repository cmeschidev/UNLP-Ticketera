# Tasks

Microservicio: `notifications` (Etapa I, N = 5). Rama: `feature/notifications/etapa1-notifications-service`,
desde `service/notifications`, que se crea desde `dev`.

## 1. Proyecto y configuración

- [x] 1.1 Crear `service/notifications` desde `dev` y la rama del change desde ella; verificar con `git log` que la rama contiene `af381e0` (lint y skills) o el `dev` vigente
- [x] 1.2 Crear `services/notifications/` con el esqueleto de los demás servicios: proyecto uv del workspace (`reflex[db]`, `redis`, `httpx`, `tenacity`, `pybreaker`, `ticketera-assets`, `ticketera-auth` y `ticketera-logging`; grupo dev con `testcontainers` y `ticketera-dbtools`), `rxconfig.py` (puertos 3005/8005, `sync_shared_assets`), `.gitignore` y las capas `domain/`, `application/`, `infrastructure/` y `presentation/`. Agregar `settings.py` (SMTP, remitente, URL de identity, cliente de servicio, intervalos, backoff, máximo de intentos y tiempo de reclamo) y `container.py` perezoso. Escribir tests unitarios de `load_settings` (valores por defecto, variables y valores inválidos). Verificar con `uv sync --all-packages`, `uv run pytest tests/unit` y `uv run ruff check`

## 2. Dominio

- [x] 2.1 Implementar el agregado `Notificacion` (origen evento o directo, estados `pendiente`/`enviada`/`fallida`, intentos, próximo intento y último error) con sus transiciones y el cálculo de backoff, y los errores de dominio. Escribir tests unitarios de cada transición válida e inválida y del backoff exponencial con tope de intentos. Verificar con `uv run pytest tests/unit`
- [x] 2.2 Implementar `Plantilla` (asunto, texto y HTML, parámetros requeridos y secretos, si admite envío directo), las plantillas `cortesia-emitida` y `completar-registro` (en español, marca tiketeAR) y la redacción de parámetros secretos. Escribir tests unitarios del renderizado (escapado HTML, parámetros faltantes) y de que `link` queda como `[redactado]` en los parámetros guardados. Verificar con `uv run pytest tests/unit`
- [x] 2.3 Implementar `ReglaDeEvento`, el parseo del envoltorio estándar y la regla `sales.cortesia.emitida` v1 (valida `data`, arma `link_registro` con la URL de identity), y los puertos `CanalEmail`, `DirectorioDeContactos`, repositorios y reloj. Escribir tests unitarios: envoltorio inválido, versión no soportada, evento sin regla, datos incompletos y cortesía válida. Verificar con `uv run pytest tests/unit`

## 3. Aplicación

- [x] 3.1 Implementar los casos de uso `RegistrarNotificacionDeEvento` (idempotente por `event_id`), `EntregarPendiente` (resolver destinatario, enviar, éxito / reintento / fallida, con falla transitoria o definitiva), `EnviarDirecto` (idempotencia por cliente y clave, 409 con otro cuerpo, 503 si el mail falla) y `ConsultarEnvios`/`VerEnvio`. Escribir tests unitarios con fakes de los puertos que cubran cada rama. Verificar con `uv run pytest tests/unit`

## 4. Infraestructura

- [x] 4.1 Escribir los modelos SQLModel y la migración (`notificacion` con `UNIQUE (event_id, plantilla)` e índice `(estado, proximo_intento_en)`, `idempotencia_envio`, `log_entry`) y los repositorios SQL: toma de pendientes con `FOR UPDATE SKIP LOCKED` e idempotencia con `INSERT ... ON CONFLICT` y `FOR UPDATE`. Escribir tests de integración (testcontainers, aprovisionando con `ticketera-db`): tablas en el schema `notifications` y nada en `public`, migrar dos veces, duplicado de `event_id` rechazado, dos tomas concurrentes de pendientes que no se pisan, dos envíos directos simultáneos con la misma clave que producen uno solo. Verificar con `uv run pytest -m integration`
- [x] 4.2 Implementar los adaptadores: `CanalEmail` SMTP (`smtplib` en un hilo, timeout de 5 s, circuit breaker `notifications:breaker:smtp`) y `DirectorioDeContactos` HTTP hacia identity (`ServiceTokenProvider` y `ServiceAuth`, timeout de 2 s, `tenacity` en el GET, circuit breaker `notifications:breaker:identity`, 404 como falla definitiva). Escribir tests unitarios con `httpx.MockTransport` (200, 404, 5xx, timeout, 401 que renueva el token) y un test de integración del SMTP contra un servidor SMTP de prueba en proceso. Verificar con `uv run pytest`
- [x] 4.3 Implementar el consumidor de Redis Streams (`XGROUP CREATE ... MKSTREAM`, `XREADGROUP`, `XACK` después de registrar, `XAUTOCLAIM` periódico, backoff si Redis falla) y la tarea periódica de entrega, ambos arrancados en el lifespan. Escribir tests de integración con Redis y PostgreSQL reales: evento con regla, duplicado, dos consumidores con el mismo `event_id`, caída antes de confirmar y reclamo, mensaje inválido y Redis detenido y vuelto. Verificar con `uv run pytest -m integration`

## 5. Presentación

- [x] 5.1 Implementar la app FastAPI con el esqueleto común (`RequestLogMiddleware`, `/health`, `/health/ready`, `/api/v1/sesion`) y los routers `POST /api/v1/envios` (`require_service` con `notifications:send`), `GET /api/v1/envios` y `GET /api/v1/envios/{envio_id}` (rol `admin`), con DTOs y errores documentados. Escribir tests de integración con la app servida, fake de `CanalEmail` y fake HTTP de identity: envío directo (201, 400, 401, 403 de usuario y de servicio sin rol, 409, 422, 503), reintento con la misma clave, link redactado en el registro, consulta con filtros y paginado, 403 y 404, y un test del OpenAPI con todos los endpoints. Verificar con `uv run pytest`
- [x] 5.2 Implementar la página `/` (sesión de identity, como los demás servicios) y `/envios` (admin, tabla con filtro por estado y "sin permiso" para otros roles), con el favicon, el logo y `ticketera.css`. Escribir tests del State (con sesión admin, sin rol, sin sesión, identity no disponible). Verificar con `uv run pytest tests/unit`
- [x] 5.3 Escribir el test de punta a punta del borde: publicar un `sales.cortesia.emitida` real en el stream y verificar que el fake de `CanalEmail` recibe un solo mail con el evento, la fecha y el enlace a completar el registro, y que el registro queda `enviada`. Con identity caída, verificar que queda `pendiente`, se reintenta y termina `fallida` al agotar los intentos sin trabar otra notificación válida. Verificar con `uv run pytest -m integration`

## 6. Contenedor, compose y documentación

- [x] 6.1 Crear el Dockerfile (assets compartidos, frontend compilado en el build), `entrypoint.sh` y el `reflex.lock`. Agregar `notifications` y `mailpit` (`axllent/mailpit:v1.33.1`, bandeja en `:8025`, healthcheck) a `docker-compose.yml`; `notifications` a `SERVICES` y `NOTIFICATIONS_DB_PASSWORD` en `db-init`; los clientes de servicio `notifications` (`identity:contact_reader`) e `identity` (`notifications:send`) en identity; y las variables en `.env.example`. Verificar con `docker compose config --quiet` y `docker compose build notifications`
- [x] 6.2 Crear `services/notifications/README.md` (responsabilidad, contratos con identity y sales, envío directo, plantillas, reintentos, variables y cómo agregar una notificación) y sumar notifications y Mailpit al `README.md` (puertos, URLs y un paso de verificación con un envío de prueba). Actualizar `docs/arquitectura.excalidraw` con el servicio y sus flujos. Verificar que los enlaces apuntan a archivos existentes y que los comandos documentados corren tal cual
- [x] 6.3 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar:
  - `notifications` y `mailpit` quedan `healthy` y el resto del sistema sigue `healthy`;
  - en `:8005` responden `/health/ready` y `/docs`;
  - un `POST /api/v1/envios` con el token de servicio del cliente `identity` (`/oauth/token`) entrega `completar-registro` y el mail aparece en `http://localhost:8025`;
  - el registro muestra `link` redactado;
  - un `sales.cortesia.emitida` cargado a mano en Redis se registra una sola vez y, sin el endpoint de identity, termina `fallida` con su error, visible en `http://localhost:3005/envios` como admin;
  - detener `notifications` no afecta a los demás servicios.
- [x] 6.4 Ejecutar `uv run ruff check .`, `uv run ruff format --check .`, `openspec validate etapa1-notifications-service --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` y archivar con `/opsx:archive etapa1-notifications-service`.
- PR de `feature/notifications/etapa1-notifications-service` contra `service/notifications`, y después `service/notifications` → `dev`.
- Proponer el change de identity: endpoint `GET /api/v1/usuarios/{user_id}/contacto` con el rol `identity:contact_reader`, página de completar registro y el pedido del link a `POST /api/v1/envios`.
