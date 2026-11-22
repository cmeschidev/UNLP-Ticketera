# identity — Identidad y acceso

Microservicio N = 1 de tiketeAR: interfaz Reflex en `http://localhost:3001` y API en
`http://localhost:8001` (Swagger en `/docs`).

Gestiona usuarios, sesiones y roles, y es el único que emite los JWT (RS256) que validan los
demás servicios con su clave pública (`GET /api/v1/auth/jwks`). Hay dos tipos de token:

| Tipo | Cómo se obtiene | `sub` | Vigencia | Refresh |
|---|---|---|---|---|
| Usuario | login (`/api/v1/auth/login` o la interfaz) | id del usuario (UUID) | 15 min | sí (cookie) |
| Servicio | `POST /api/v1/oauth/token` (client credentials) | `svc:<client_id>` | 5 min | no |

## Clientes de servicio

Un cliente de servicio es un microservicio que llama a la API de otro, por ejemplo `sales`
creando intentos de pago en payments. No es un usuario: no hace login, no tiene sesiones y no
aparece en la administración de usuarios.

### Declarar un cliente

Los clientes se declaran por variables de entorno de identity. identity los sincroniza al
arrancar: crea los nuevos, actualiza roles y secretos y desactiva los que ya no están en la lista.

```bash
SERVICE_CLIENTS=sales,payments-simulador
SERVICE_CLIENT_SALES_SECRET=dev-sales-secret-change-me     # 16 caracteres o más
SERVICE_CLIENT_SALES_ROLES=payments:client,catalog:reader  # solo roles <servicio>:<rol>
SERVICE_TOKEN_TTL_SECONDS=300
```

- El `<ID>` de las variables es el `client_id` en mayúsculas con `-` cambiado por `_`
  (`payments-simulador` usa `SERVICE_CLIENT_PAYMENTS_SIMULADOR_SECRET`).
- Un cliente solo puede tener roles con prefijo de servicio. Un rol de negocio (`admin`,
  `event_owner`, `customer`), un secreto corto o faltante, o un `client_id` que no sea
  `[a-z0-9-]+` hacen fallar el arranque con un mensaje que nombra la variable.
- identity guarda solo el hash argon2 del secreto. Los secretos del `docker-compose.yml` son
  **solo de desarrollo**: fuera de la máquina local, definirlos con variables de entorno del
  despliegue.

### Pedir un token

```bash
# credenciales en HTTP Basic (recomendado)
curl -s -u sales:dev-sales-secret-change-me -d grant_type=client_credentials \
  http://localhost:8001/api/v1/oauth/token

# o en el cuerpo
curl -s -d grant_type=client_credentials -d client_id=sales \
  -d client_secret=dev-sales-secret-change-me http://localhost:8001/api/v1/oauth/token
```

Respuesta: `{"access_token": "...", "token_type": "Bearer", "expires_in": 300}`. El token tiene
`sub` `svc:sales`, los roles del cliente y `token_use` `service`. Se usa como cualquier access
token: `Authorization: Bearer <token>`.

| Código | Cuerpo | Cuándo |
|---|---|---|
| 200 | token | credenciales correctas |
| 400 | `{"error": "invalid_request"}` | falta un dato o se mandan credenciales por dos vías |
| 400 | `{"error": "unsupported_grant_type"}` | `grant_type` distinto de `client_credentials` |
| 401 | `{"error": "invalid_client"}` | cliente inexistente, inactivo o secreto incorrecto (no se distingue cuál) |
| 429 | `{"error": "slow_down"}` y `Retry-After` | 10 fallos de ese cliente desde la misma IP en 5 minutos |

## Tests

```bash
uv run pytest -m "not integration"   # unitarios
uv run pytest                        # todos (requiere Docker: PostgreSQL y Redis con testcontainers)
```
