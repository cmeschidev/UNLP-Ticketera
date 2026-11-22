# Tasks

## 1. identity: dominio

- [x] 1.1 Crear el agregado `ClienteDeServicio` en `domain/` con la invariante de solo roles con prefijo de servicio y `client_id` `[a-z0-9-]+`; verificar con tests unitarios de creación válida, rol de negocio rechazado e id inválido
- [x] 1.2 Agregar la interfaz `RepositorioClientesDeServicio` en `domain/repositories.py` y su fake en `tests/unit/fakes.py`; verificar que `test_domain_dependencies.py` sigue pasando (el dominio no importa infraestructura)

## 2. identity: configuración

- [x] 2.1 Leer `SERVICE_CLIENTS`, `SERVICE_CLIENT_<ID>_SECRET`, `SERVICE_CLIENT_<ID>_ROLES` y `SERVICE_TOKEN_TTL_SECONDS` en `settings.py`, con validación que falla nombrando la variable; verificar con tests unitarios de secreto faltante, secreto corto, rol de negocio, id inválido y TTL no numérico

## 3. identity: aplicación

- [x] 3.1 Agregar `emitir_servicio(client_id, roles)` al puerto `TokenIssuer` y a `JwtTokenIssuer` (`sub` `svc:<id>`, `token_use` `service`, TTL de servicio); verificar con un test que decodifica el token con el JWKS y comprueba los claims, y otro que confirma que el token de usuario no tiene `token_use`
- [x] 3.2 Implementar el caso de uso `SincronizarClientesDeServicio` (crear, actualizar roles, rehashear solo si cambió el secreto, desactivar los quitados); verificar con tests unitarios de primer arranque, arranque repetido sin cambios, secreto rotado y cliente quitado
- [x] 3.3 Implementar el caso de uso `EmitirTokenDeServicio` con verificación contra hash ficticio para clientes inexistentes o inactivos, y registro del rate limit solo en fallos; verificar con tests unitarios de éxito, secreto incorrecto, inexistente, inactivo, bloqueo por fallos y limitador no disponible (fail-open)
- [x] 3.4 Llamar a `SincronizarClientesDeServicio` en el arranque del contenedor después del admin inicial; verificar con el test de arranque (`test_app_arranque.py`)

## 4. identity: infraestructura

- [x] 4.1 Agregar las tablas `cliente_servicio` y `cliente_servicio_rol` en `infrastructure/models.py` y generar la migración con `reflex db makemigrations`, con `downgrade`; verificar con `test_migrations.py` que crea y borra las tablas en el schema `identity`
- [x] 4.2 Implementar el repositorio SQL y el advisory lock de la sincronización; verificar con tests de integración de guardado y lectura y de dos sincronizaciones simultáneas que dejan un solo cliente
- [x] 4.3 Extender el rate limiter con las claves `identity:ratelimit:oauth:client:<sha256(id)>:ip:<ip>` (10 fallos en 5 min) y `identity:ratelimit:oauth:ip:<ip>` (30 pedidos por minuto); verificar con un test de integración contra Redis

## 5. identity: presentación

- [x] 5.1 Agregar el router `POST /api/v1/oauth/token` con cuerpo form-urlencoded o HTTP Basic, errores RFC 6749 (400, 401 con `WWW-Authenticate`, 429 con `Retry-After`) y `Cache-Control: no-store`; verificar con tests de integración de cada respuesta, 5 pedidos concurrentes con `jti` distintos y respuesta sin cookies ni refresh token
- [x] 5.2 Documentar el endpoint en OpenAPI (summary, tags, response model y errores); verificar con `test_openapi.py` que el path y sus respuestas aparecen
- [x] 5.3 Verificar que ni el secreto ni el token aparecen en los logs ni en la bitácora de solicitudes, con un test de integración que captura los logs de un pedido fallido y de uno exitoso
- [x] 5.4 Verificar con un test de integración que `POST /api/v1/auth/login` con `sales` y su secreto responde 401

## 6. Despliegue y documentación

- [x] 6.1 Agregar las variables de clientes de servicio con defaults a `docker-compose.yml` y `.env.example`; verificar con `docker compose config` que identity las recibe
- [x] 6.2 Documentar en el README y en el README de identity cómo declarar un cliente, cómo pedir un token con `curl` y que los secretos por defecto son solo de desarrollo; verificar ejecutando el `curl` documentado contra el sistema levantado
- [x] 6.3 Desde un clon limpio y solo con Docker, levantar el sistema con `docker compose up --build`, pedir un token para `sales` con el `curl` del README y comprobar que valida con el JWKS y que un secreto incorrecto da 401

## Workflow follow-up

- Archivar el change y agregar su entrada en `docs/bitacora.md`.
- PR de `feature/identity/etapa1-identity-service-clients` a `service/identity`.
