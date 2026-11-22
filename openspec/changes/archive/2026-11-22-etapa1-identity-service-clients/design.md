# Design

## Context

- identity emite tokens de usuario con `JwtTokenIssuer.emitir(usuario_id, roles)` (RS256, `kid`,
  claims `sub`, `roles`, `iat`, `exp`, `iss`, `jti`) y publica la clave en
  `GET /api/v1/auth/jwks`.
- `ticketera-auth` valida con esos claims obligatorios y `verify_aud` desactivado, así que un
  token con claims extra (`token_use`) pasa por el validador actual sin cambios.
- `Rol.crear` ya acepta roles con prefijo de servicio (`<servicio>:<rol>`).
- El login tiene rate limit en Redis con ventana fija y fail-open (`infrastructure/ratelimit.py`).
- El admin inicial y los usuarios demo se aseguran al arrancar con casos de uso idempotentes
  (`AsegurarAdminInicial`, `AsegurarUsuariosDemo`). Los clientes de servicio siguen el mismo
  patrón.

## Goals / Non-Goals

**Goals:**
- Tokens de servicio con el mismo formato y la misma clave que los de usuario, para que todo
  servicio los valide con el código que ya tiene.
- Clientes declarados en la configuración del despliegue, sin pantallas ni API de alta.

**Non-Goals:**
- Audiencia (`aud`) por servicio destino: el destino ya queda acotado por el prefijo del rol
  (`payments:client` solo sirve en payments).
- Pantalla o API de administración de clientes de servicio.
- Cómo los servicios piden, cachean y exigen tokens de servicio: es
  `etapa1-platform-service-tokens`.
- mTLS o rotación automática de secretos.

## Decisions

### Contexto y agregado

Bounded context identity. Agregado nuevo `ClienteDeServicio` (`client_id`, `secret_hash`,
`roles: frozenset[Rol]`, `activo`, `creado_en`, `actualizado_en`), con la invariante "solo roles
con prefijo de servicio". No emite eventos de dominio: ningún servicio necesita enterarse del
alta o la baja de un cliente.

### Endpoint

| Método y path | `POST /api/v1/oauth/token` |
|---|---|
| Rol | ninguno: autentica con las credenciales del cliente |
| Request | `application/x-www-form-urlencoded`: `grant_type`, `client_id`, `client_secret`; o `client_id:client_secret` en `Authorization: Basic` (RFC 6749 §2.3.1) |
| 200 | `{"access_token": str, "token_type": "Bearer", "expires_in": int}` con `Cache-Control: no-store` |
| 400 | `{"error": "invalid_request" \| "unsupported_grant_type"}` |
| 401 | `{"error": "invalid_client"}` y `WWW-Authenticate: Basic realm="identity"` |
| 429 | `{"error": "slow_down"}` y `Retry-After` |

Formato y códigos de error siguen RFC 6749 §5.2 en lugar del formato de error de FastAPI, porque
es lo que espera cualquier cliente OAuth. El endpoint queda documentado en OpenAPI con esos
esquemas.

El middleware de la bitácora (`ticketera-logging` + `ticketera-auth`) rechaza con 401 cualquier
`Authorization` que no sea `Bearer`, antes de llegar al endpoint. Para aceptar HTTP Basic sin
cambiar ese comportamiento en los demás endpoints, identity agrega `BasicCredentialsMiddleware`
por fuera de la bitácora: solo en `/api/v1/oauth/token` saca el header `Authorization: Basic` del
request y lo deja en `request.state` para el endpoint. Así el request queda registrado como
anónimo y el secreto no llega a ningún log. En cualquier otro endpoint, un Basic se sigue
rechazando con 401.

Se eligió client credentials en lugar de una API key fija por servicio: el token es un JWT que
cualquier servicio valida sin consultar a identity, vence en minutos y lleva los roles. Con una
API key, cada servicio destino tendría que conocer las claves de los demás o consultar a identity
en cada request.

### Emisión

`JwtTokenIssuer` gana `emitir_servicio(client_id, roles)`, que reutiliza la firma y agrega
`token_use: "service"` con `sub` `svc:<client_id>` y el TTL de servicio. El prefijo `svc:` hace que
el `sub` nunca coincida con un id de usuario (UUID) y que la bitácora de solicitudes muestre
`user_id=svc:sales` sin cambios en el middleware.

Los tokens de usuario no llevan `token_use`: `ticketera-auth` trata su ausencia como token de
usuario. Así no cambia ningún token ni ningún test existente.

### Secretos y verificación

Hash con el mismo `Argon2Hasher` de las contraseñas. Para no dar una señal de tiempo que revele si
el `client_id` existe, un cliente inexistente o inactivo verifica contra un hash ficticio fijo
antes de responder 401.

Argon2 por pedido cuesta del orden de decenas de milisegundos. Es aceptable porque cada servicio
pide un token cada varios minutos (lo cachea `ticketera-auth`), no uno por request.

### Configuración y sincronización

`SERVICE_CLIENTS=sales,payments-simulador`; el `<ID>` de las variables es el `client_id` en
mayúsculas con `-` cambiado por `_` (`SERVICE_CLIENT_PAYMENTS_SIMULADOR_SECRET`). `settings.py`
valida todo al cargar y el arranque falla con el nombre de la variable.

El caso de uso `SincronizarClientesDeServicio` corre en el arranque, después del admin inicial,
dentro de una transacción con `pg_advisory_xact_lock` para que dos réplicas no se pisen:
- crea los que faltan;
- actualiza los roles si cambiaron;
- vuelve a hashear solo si el secreto configurado no verifica contra el hash guardado;
- desactiva los que ya no están en la lista.

La tabla `identity.cliente_servicio` tiene `client_id` como clave primaria, lo que agrega una
segunda garantía contra duplicados. Los roles se guardan en `identity.cliente_servicio_rol`.

### Rate limit

Se reutiliza el limitador de Redis con prefijo
`identity:ratelimit:oauth:client:<sha256(client_id)>:ip:<ip>` (más `identity:ratelimit:oauth:ip:<ip>`, 30 pedidos por minuto), una ventana de 5 minutos y 10 fallos. Solo
cuentan los pedidos fallidos y el limitador es fail-open, igual que el login: con Redis caído se
emiten tokens y se registra una advertencia.

### Docker compose

No hay contenedores nuevos. identity recibe:
- `SERVICE_CLIENTS` (por defecto `sales,payments-simulador`);
- `SERVICE_CLIENT_SALES_SECRET`, por defecto `dev-sales-secret-change-me`;
- `SERVICE_CLIENT_SALES_ROLES`, por defecto `payments:client`;
- `SERVICE_CLIENT_PAYMENTS_SIMULADOR_SECRET`, por defecto `dev-simulador-secret-change-me`;
- `SERVICE_CLIENT_PAYMENTS_SIMULADOR_ROLES`, por defecto `payments:client`;
- `SERVICE_TOKEN_TTL_SECONDS`, por defecto `300`.

El README explica que esos secretos son solo para desarrollo. El healthcheck no cambia.

### Interacción con otros servicios

La llamada es sincrónica: un servicio llama al endpoint de token cuando necesita uno. Si identity
no responde, el servicio que lo llama no puede autenticar sus requests internos. Su
comportamiento degradado lo define cada consumidor y la caché de `ticketera-auth`, que reutiliza
el token vigente hasta su vencimiento.

## Risks / Trade-offs

- [Secretos de desarrollo con default en el compose] → El nombre `change-me`, la longitud mínima
  y la nota del README. En producción se definen por variables de entorno del despliegue.
- [Un token robado sirve hasta 5 minutos] → Vigencia corta, nunca se registra y viaja solo entre
  contenedores. Desactivar el cliente no revoca un token ya emitido; se acepta por la vigencia
  corta.
- [Argon2 en un endpoint sin autenticar puede usarse para cargar la CPU] → El rate limit por
  cliente e IP y el límite general de intentos por IP del login, aplicado también a este
  endpoint.

## Migration Plan

1. Migración Alembic que crea `cliente_servicio` y `cliente_servicio_rol` en el schema
   `identity`, con `downgrade` que las borra.
2. Desplegar identity con las variables nuevas. Los servicios existentes no cambian.
3. Rollback: revertir el despliegue y aplicar el `downgrade`. Los tokens de servicio vencen solos.
