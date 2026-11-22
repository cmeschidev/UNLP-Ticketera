# Tasks

## 1. ticketera-auth: lado entrante

- [x] 1.1 Agregar `PrincipalKind` y `Principal.kind` / `is_service`, y clasificar en `TokenValidator` por `token_use` (sin claim o `user` → usuario, `service` → servicio, otro → inválido); verificar con tests unitarios de los tres casos
- [x] 1.2 Rechazar en `TokenValidator` los tokens de servicio que llegan por cookie; verificar con un test unitario y con un test de `resolve_page_session` que devuelve el resultado de sesión inválida
- [x] 1.3 Hacer que `current_user` y `require_roles` rechacen tokens de servicio con 403 y agregar `require_roles(..., servicios=True)`, `current_principal` y `require_service(*roles)`; verificar con tests de FastAPI para cada fila de la tabla del design (401, 403 por tipo, 403 por rol, éxito)
- [x] 1.4 Verificar que el log del rechazo por tipo de token registra el motivo y el `user_id` `svc:<id>` sin el token, con un test que captura los logs

## 2. ticketera-auth: lado saliente

- [x] 2.1 Agregar `httpx` como dependencia del paquete con `uv add` y verificar que `uv sync --locked` pasa
- [x] 2.2 Implementar `ServiceClientConfig` con `SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET` y `AUTH_TOKEN_URL` (default del compose); verificar con tests de defaults, variable faltante nombrada en el error y URL inválida
- [x] 2.3 Implementar `ServiceTokenProvider` (caché, renovación al 80% de `expires_in`, un solo pedido concurrente, `invalidate` condicional, intervalo tras fallo, `ServiceTokenUnavailable`); verificar con tests sobre `httpx.MockTransport`: token reutilizado, renovación por vencer, 20 llamadas simultáneas con un solo pedido, identity caído con timeout, `invalid_client` sin secreto en el log y fallos seguidos sin pedidos
- [x] 2.4 Implementar `ServiceAuth` (`httpx.Auth` asíncrono) con el reintento único ante 401; verificar con tests de token adjuntado, 401 seguido de éxito y 401 persistente con un solo reintento

## 3. ticketera-auth: helpers de prueba y documentación

- [x] 3.1 Agregar `issue_service_token` y `fake_token_endpoint` a `ticketera_auth.testing`; verificar con un test que llama a un endpoint con `require_service` usando un token de prueba, sin red
- [x] 3.2 Documentar en el README del paquete los tipos de token, las cuatro dependencias y el uso de `ServiceAuth` con un ejemplo; verificar que el ejemplo corre como test (doctest o test que copia el snippet)

## 4. Integración

- [x] 4.1 Correr `uv run pytest` en `packages/ticketera-auth` y en identity, catalog, sales y payments y verificar que todo pasa sin cambios en los servicios
- [x] 4.2 Con `etapa1-identity-service-clients` integrado y desde un clon limpio, levantar el sistema con `docker compose up --build`, obtener un token de `sales` y verificar que `GET /api/v1/sesion` de catalog responde 403 con ese token y 200 con un token de usuario

## Workflow follow-up

- Archivar el change y agregar su entrada en `docs/bitacora.md`.
- PR de `feature/platform/etapa1-platform-service-tokens` a `service/platform`.
