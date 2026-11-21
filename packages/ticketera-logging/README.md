# ticketera-logging

Logging estructurado y bitácora de solicitudes HTTP comunes a todos los microservicios de la
Ticketera. Cada evento sale como una línea JSON con `timestamp` (UTC), `level`, `service`,
`logger` y `event`, más `request_id` y `user_id` cuando están en el contexto, por:

- **stdout**, siempre;
- **archivo**, con rotación diaria a medianoche UTC y 30 archivos de historial;
- **base de datos** (tabla `log_entry` del schema del servicio), si `LOG_TO_DB` está activado.
  La escritura es asíncrona: una base lenta o caída no bloquea ni rompe al servicio.

Los logs de librerías que usan el `logging` estándar (uvicorn, SQLAlchemy, etc.) salen con el
mismo formato y por los mismos destinos. Los valores de las claves sensibles (`password`,
`token`, `access_token`, `refresh_token`, `authorization`, `secret`, `api_key`, sin distinguir
mayúsculas, también anidadas) se reemplazan por `***` en todos los destinos.

El paquete no depende de Reflex ni de FastAPI: el middleware es ASGI puro.

## API pública

| Elemento | Uso |
|---|---|
| `configure_logging(service_name)` | Lee la configuración del entorno y arma los handlers. Se llama una vez al iniciar el servicio. |
| `get_logger(name=None)` | Devuelve un logger de structlog: `log.info("usuario_creado", email=...)`. |
| `shutdown_logging()` | Escribe en la base los eventos encolados y detiene esa salida. Ya está registrado con `atexit`. |
| `RequestLogMiddleware(app, authenticator=None, exclude_paths=("/health", "/health/ready"))` | Bitácora HTTP: registra un evento `http_request` por request. |
| `Authenticator`, `AuthResult`, `AuthOutcome` | Contrato del mecanismo de autenticación que provee cada servicio. |
| `get_auth_result(request)` | Resultado de la autenticación del request en curso (anónimo si no hay ninguno), con el `principal` adjunto. |
| `outgoing_headers()` | Headers (`X-Request-ID`) a agregar al llamar a otro servicio. |
| `bind_user(user_id)` | Agrega `user_id` al contexto del request en curso. |
| `LogEntry` | Modelo SQLModel de la tabla `log_entry`. |

## Variables de entorno

| Variable | Valor |
|---|---|
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL`. Por defecto `INFO`. Un valor inválido hace fallar `configure_logging` con `ValueError`. |
| `LOG_FILE_PATH` | Ruta del archivo de log. Por defecto `logs/<servicio>.log` (relativa al directorio de trabajo); la carpeta se crea si no existe. |
| `LOG_TO_DB` | `true`/`false`/`1`/`0`. Por defecto `false`: no se abre ninguna conexión para logging. |
| `DATABASE_URL` | La del servicio (`postgresql+psycopg://...`). Obligatoria solo con `LOG_TO_DB`. |

## Ejemplo mínimo

```python
from fastapi import FastAPI

from ticketera_logging import AuthResult, RequestLogMiddleware, configure_logging, get_logger

configure_logging("identity")
log = get_logger(__name__)


async def authenticator(headers: dict[str, str]) -> AuthResult:
    """Los nombres de los headers llegan en minúsculas."""
    authorization = headers.get("authorization")
    if authorization is None:
        return AuthResult.anonymous()
    if authorization == "Bearer demo":  # identity validará el JWT acá
        return AuthResult.authenticated("u-123")
    return AuthResult.rejected()


app = FastAPI()
app.add_middleware(RequestLogMiddleware, authenticator=authenticator)


@app.get("/api/v1/ping")
async def ping():
    log.info("ping_recibido")  # incluye request_id y user_id
    return {"ok": True}


if __name__ == "__main__":
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        client.get("/api/v1/ping", headers={"Authorization": "Bearer demo"})
        client.get("/api/v1/ping", headers={"Authorization": "Bearer otro"})  # 401
```

Al ejecutarlo se emiten, por stdout y en `logs/identity.log`, el evento `ping_recibido` y dos
eventos `http_request` (200 `authenticated` y 401 `rejected`) con su `request_id`, `route`,
`status_code` y `duration_ms`.

El middleware, en este orden: inicia el timer, toma `X-Request-ID` (si es válido) o genera uno,
llama al autenticador, ejecuta el endpoint y registra `http_request`. La respuesta incluye
`X-Request-ID`. Con credenciales rechazadas responde 401 sin ejecutar el endpoint; si el
endpoint lanza una excepción, registra `status_code=500` y `error_type` y la relanza. No
registra headers ni cuerpos, y enmascara los parámetros sensibles del query string.

### Código de rechazo y resultado para el endpoint

Un rechazo responde 401 con `WWW-Authenticate: Bearer`. Si el mecanismo no puede verificar
las credenciales (por ejemplo, porque no obtiene las claves del servicio de identidad), puede
indicar otro código; solo una respuesta 401 lleva `WWW-Authenticate`:

```python
return AuthResult.rejected("Servicio de identidad no disponible", status_code=503)
```

Al aceptar un request, el mecanismo puede adjuntar los datos del usuario, que el endpoint lee
con `get_auth_result` sin volver a autenticar (el resultado queda en `scope["state"]["auth"]`,
también para los anónimos):

```python
from fastapi import Request

from ticketera_logging import AuthResult, get_auth_result

# en el mecanismo
return AuthResult.authenticated("u-123", principal={"roles": ["customer"]})


# en el endpoint
@app.get("/api/v1/yo")
async def yo(request: Request):
    auth = get_auth_result(request)  # AuthOutcome.ANONYMOUS si no hubo credenciales
    return {"user_id": auth.user_id, "datos": auth.principal}
```

Para propagar el `request_id` a otro servicio:

```python
httpx.get("http://eventos:8002/api/v1/eventos", headers=outgoing_headers())
```

## Uso en una app Reflex

Reflex expone su backend como una app ASGI que puede envolverse con `api_transformer`:

```python
import reflex as rx

from ticketera_logging import RequestLogMiddleware, configure_logging

configure_logging("identity")

# authenticator: el mismo del ejemplo mínimo
app = rx.App(
    api_transformer=lambda asgi_app: RequestLogMiddleware(asgi_app, authenticator=authenticator),
)
```

Los scopes `websocket` (los eventos de estado de Reflex) y `lifespan` pasan sin registrarse.
Si el servicio se ejecuta con uvicorn directamente, usar `log_config=None` para que uvicorn no
instale sus propios handlers, y `access_log=False`, porque `http_request` ya cubre el acceso.

## Tabla `log_entry` en las migraciones

`LogEntry` es un modelo `SQLModel` con `table=True` y sin schema explícito: queda en el schema
propio del servicio porque su usuario tiene `search_path` fijado a ese schema
(ver `ticketera-db`). Para que `reflex db makemigrations` (Alembic) la incluya, importarla en el
módulo de modelos del servicio:

```python
from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla en SQLModel.metadata)
```

Columnas: `id`, `timestamp`, `level`, `service`, `logger`, `event`, `request_id`, `user_id` y
`payload` (JSONB con el evento completo), con índices sobre `timestamp`, `event` y `request_id`.
La bitácora se consulta con:

```sql
SELECT timestamp, request_id, payload->>'status_code', payload->>'duration_ms'
FROM log_entry WHERE event = 'http_request' ORDER BY timestamp DESC;
```

## Tests

```bash
uv run pytest -m "not integration"   # unitarios
uv run pytest -m integration         # requiere Docker (PostgreSQL con testcontainers)
```
