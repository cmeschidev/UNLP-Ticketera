# Tasks

Todo en `services/sales`. Sin commits hasta que el usuario lo pruebe en local.

## 1. Configuración

- [x] 1.1 Sumar a `settings.py` `INVITADO_TOKEN_TTL_HORAS` (24), `INVITADO_MAX_RESERVAS_ACTIVAS` (2), `INVITADO_RESERVAS_POR_IP` (10), `INVITADO_RESERVAS_VENTANA_MINUTOS` (10), `INVITADO_TOKENS_POR_IP` (5), `INVITADO_TOKENS_VENTANA_MINUTOS` (60), con la validación de entero positivo existente, y `COOKIE_SECURE` (false) y `COOKIE_DOMAIN` (vacío); documentarlas en `docker-compose.yml` y `.env.example` (design D8); verificar con tests de `test_settings.py` (por defecto, válidas e inválidas)

## 2. Dominio

- [x] 2.1 Valor `Dueño` (exactamente uno de `usuario_id` o `invitado_id`, con su clave `u:<id>` / `i:<id>`) y `Reserva` con `dueño` en lugar de `usuario_id` obligatorio; `ReservaCreada` con `usuario_id` nulo e `invitado: true` para un invitado (design D1 y D6); verificar con tests de `test_dominio_reservas.py`: un dueño sin ids o con los dos falla, y el evento de un invitado no tiene `usuario_id` ni ningún token
- [x] 2.2 `TokenInvitado` (id, hash, creado_en, vence_en, `vigente(ahora)`) y la generación y el hash del token (`secrets.token_urlsafe(32)`, `sha256`) (design D2); verificar con tests unitarios: dos tokens distintos, el hash no es el token, vencido a las 24 h
- [x] 2.3 Errores nuevos `DemasiadasReservasActivas` (409 `TOO_MANY_ACTIVE_RESERVATIONS`) y `DemasiadosPedidos` (429 `TOO_MANY_REQUESTS`, con los segundos de espera), y puertos `RepositorioDeInvitados` y `LimitadorDeInvitados`; verificar que los fakes de los tests unitarios los implementan

## 3. Base de datos

- [x] 3.1 Modelos y migración de Alembic sobre `c3e8a5f1d6b2`: tabla `token_invitado`, `reserva.invitado_id` con FK, `reserva.usuario_id` e `intento_reserva.usuario_id` nulos, `intento_reserva.invitado_id`, el `CHECK (num_nonnulls(usuario_id, invitado_id) = 1)`, `uq_reserva_invitado_clave` y el índice parcial de activas (design D1); `downgrade` que falla si hay filas con `invitado_id`; verificar con `test_migrations.py` (upgrade, downgrade sin invitados, downgrade rechazado con invitados, modelos iguales a las migraciones) y `test_restricciones.py` (sin dueño, con dos dueños, clave duplicada de un invitado)
- [x] 3.2 Repositorio SQL: alta y búsqueda por hash de `token_invitado`, búsqueda de idempotencia y advisory lock por clave del dueño, advisory lock por invitado y conteo de reservas activas, y el intento de reserva con `invitado_id`; verificar con tests de `test_repositorio_reservas.py`
- [x] 3.3 `LimitadorRedis` de ventana fija (`INCR` + `EXPIRE NX`) con las claves `sales:ratelimit:invitado:reservas:ip:<ip>` y `…:tokens:ip:<ip>`, fail-open ante cualquier error de Redis (design D5); verificar con tests de integración contra Redis (límite, `Retry-After` igual al TTL, ventanas independientes) y un test unitario con un cliente que falla

## 4. Casos de uso

- [x] 4.1 `ReservarEntradas` recibe un `Dueño` (o un pedido de invitado con token opcional e IP) y sigue el orden de design D5: reintento idempotente sin límites, límite de reservas por IP, límite de tokens por IP y emisión, y en la transacción el lock del invitado, el de `(dueño, clave)` y el conteo de activas; devuelve el token emitido cuando lo hay; verificar con tests de `test_casos_reservas.py` para cada camino (usuario sin límites, invitado nuevo, invitado con token, token vencido o desconocido → nuevo, tercera activa → 409, reintento al límite → 200, 429 por reservas y por tokens sin emitir token, Redis caído → solo límite por token)
- [x] 4.2 Registro de intentos con `invitado_id` (o sin dueño si se rechazó antes de emitir token), sin token ni IP; verificar con tests de los rechazos 409 y 429 de un invitado
- [x] 4.3 `ConsultarReserva` autoriza por sesión, por token de invitado o `admin` (design D3); verificar con tests: invitado dueño, otro invitado → no encontrada, usuario que además tiene el token de su reserva de invitado → la ve
- [x] 4.4 Test de integración de concurrencia en `test_reservas_concurrencia.py`: dos invitados por el mismo asiento (uno gana), 5 reintentos simultáneos de un invitado con la misma clave (una reserva) y 3 reservas simultáneas de un token con 1 activa (una sola pasa)

## 5. API

- [x] 5.1 Dependencia `dueño_del_pedido` (design D3): access token inválido → 401, servicio o sin `customer` → 403, `admin` o `event_owner` → 403, `customer` → usuario, sin access token → invitado con `X-Guest-Token` o la cookie; usarla en `POST /api/v1/reservations` y en `GET /api/v1/reservations/{id}` (401 sin ninguna credencial); verificar con tests de `test_api_reservas.py`
- [x] 5.2 Respuesta del `POST` de un invitado: `X-Guest-Token` y `Set-Cookie tiketear_invitado` (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age`, `Secure` y `Domain` de la configuración) solo cuando se emite el token; 409 `TOO_MANY_ACTIVE_RESERVATIONS` y 429 `TOO_MANY_REQUESTS` con `Retry-After`; documentar los códigos en el OpenAPI; verificar con tests de integración de la API, incluido que el token no aparece en el registro de pedidos
- [x] 5.3 `GET /api/v1/invitado/sesion?token=&next=` (design D4): 303 a `SALES_UI_URL + next` con la cookie si el token es válido y tiene menos de 2 minutos; sin cookie si no; `next` externo o `//…` → `/`; verificar con tests de integración de cada caso

## 6. Páginas

- [x] 6.1 `/eventos/{id}`: sin sesión, "Reservar" reserva como invitado con la cookie del navegador o con un token nuevo guardado en el estado del backend para los reintentos, y redirige a `/api/v1/invitado/sesion` cuando lo emitió o directo a `/reservas/{id}` si no; mensajes de los límites (design D4 y D7); la IP sale de `router.session.client_ip`; verificar con tests de `test_pagina_evento.py` (sin sesión con y sin cookie, reintento tras un asiento tomado sin emitir otro token, límites, y con sesión igual que hoy)
- [x] 6.2 `/reservas/{id}`: dueño por sesión o por cookie de invitado; sin sesión y sin ser dueño → login; reserva de invitado sin "Pagar", con el aviso "El pago sin cuenta todavía no está disponible" (design D7); verificar con tests de `test_pagina_reserva.py`
- [x] 6.3 Actualizar el README de sales (reserva sin sesión, token de invitado, límites, variables y el endpoint de entrega) y verificar que coincide con `settings.py` y la API

## 7. Verificación

- [x] 7.1 Correr `uv run pytest` en `services/sales`, `uv run ruff check` y `uv run ruff format --check` desde la raíz, y `openspec validate etapa2-sales-reserva-invitado --strict`; todo en verde
- [x] 7.2 Con Docker solamente, `docker compose up --build` desde este worktree: en una ventana privada, sin sesión, reservar desde la página de un evento y llegar a `/reservas/{id}` sin pasar por el login, con la cookie `tiketear_invitado` `HttpOnly`; volver a reservar y ver la tercera rechazada por el límite; con sesión de `customer`, reservar igual que antes; un admin sigue sin poder reservar; por API, reservar sin token y recibir `X-Guest-Token`
- [x] 7.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear

## Workflow follow-up

- Después de la confirmación: commits de propuesta, implementación y archivo (`openspec archive`), con su entrada en `docs/bitacora.md`, y PR a `service/sales`.
- Actualizar el estado del issue 03 en `.scratch/compra-sin-sesion/` y desbloquear el 04.
- No llevar `service/sales` a `dev` hasta tener el issue 04, salvo que el equipo acepte el aviso de pago no disponible como estado intermedio.
