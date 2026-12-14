# dashboard — Estado del sistema

Microservicio N = 7 de tiketeAR: interfaz Reflex en `http://localhost:3007` y API en
`http://localhost:8007` (Swagger en `/docs`). Solo lo usa `admin`: el menú de usuario muestra
"Dashboard" a ese rol y cualquier otro recibe 403.

Muestra en una sola página si cada servicio está disponible, el estado de sus dependencias (PostgreSQL,
Redis) y los indicadores que publica, más el estado del mail simulado. No tiene base ni Redis propios:
no depende de lo que muestra, y si un servicio se cae el panel lo sigue mostrando.

## De dónde sale cada dato

| Dato | Fuente | Autenticación |
|---|---|---|
| Disponible, salud y dependencias | `GET <servicio>/health/ready` (200: `ok`; 503 con cuerpo `ReadyOut`: `degradado`) | ninguna |
| Versión, dependencias extra e indicadores | `GET <servicio>/api/v1/estadisticas`, con el contrato de [`ticketera-estadisticas`](../../packages/ticketera-estadisticas/README.md) | token de servicio del cliente `dashboard` (`<servicio>:stats_reader`) |
| Mail | `GET <mailpit>/readyz` | ninguna |

Las consultas se hacen en vivo y en paralelo. Si identity no entrega el token, la salud igual se muestra
y los indicadores quedan "sin token de servicio".

## Motivos de no disponible

| Motivo | Cuándo |
|---|---|
| `timeout` | no respondió dentro de `DASHBOARD_TIMEOUT_SEGUNDOS`. El valor por defecto, 6 s, cubre los ~4 s que tarda Docker en resolver el nombre de un contenedor detenido: un servicio con su Redis caído sigue apareciendo disponible y `degradado` |
| `error de conexión` | contenedor detenido o nombre que no resuelve |
| `error HTTP <código>` | respondió otro código (en salud, distinto de 200 y 503) |
| `formato inválido` | el cuerpo no cumple el contrato |
| `sin token de servicio` | identity no entregó el token dentro de `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS` (solo indicadores) |
| `todavía no publica estadísticas` | la ruta de estadísticas responde 404 (solo indicadores; el servicio sigue disponible) |

## Caché y refresco

Cada respuesta se guarda `DASHBOARD_CACHE_SEGUNDOS` (25 s) por servicio y consulta: dos pedidos dentro de
ese plazo no generan consultas nuevas, y pedidos simultáneos comparten la misma consulta en curso. El
botón "Refrescar" de la página (o `GET /api/v1/panel?refrescar=true`) ignora la caché. La página se
actualiza sola cada 30 s mientras está abierta, durante dos horas como máximo.

## API

| Ruta | Quién | Qué |
|---|---|---|
| `GET /api/v1/panel?refrescar=` | `admin` | el panel completo: `generado_en`, `mail` y `servicios[]` con `disponible`, `motivo`, `salud`, `dependencias`, `version`, `indicadores`, `indicadores_motivo` y la hora de cada consulta |
| `GET /health`, `GET /health/ready` | público | siempre 200: el dashboard no tiene dependencias propias |

## Configuración

| Variable | Por defecto | Qué |
|---|---|---|
| `DASHBOARD_SERVICIOS` | los seis servicios (identity, catalog, sales, payments, notifications y recommendations) por su nombre en la red del compose | `nombre=url` separados por coma |
| `DASHBOARD_MAILPIT_URL` | `http://mailpit:8025` | vacía: sin chequeo del mail (`sin_chequeo`) |
| `DASHBOARD_TIMEOUT_SEGUNDOS` | `6` | plazo de cada consulta a un servicio |
| `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS` | `10` | plazo para conseguir el token de servicio, que no se descuenta del de cada servicio |
| `DASHBOARD_CACHE_SEGUNDOS` | `25` | vida de cada respuesta guardada |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `dashboard` / `dev-dashboard-secret-change-me` | cliente de servicio en identity |
| `DASHBOARD_UI_PORT` / `DASHBOARD_API_PORT` | `3007` / `8007` | puertos publicados (compose) |

Un valor inválido hace fallar el arranque con un mensaje que nombra la variable.

## Sumar un servicio

1. El servicio publica `GET /api/v1/estadisticas` con `ticketera-estadisticas` (ver su README). Mientras
   no lo haga, el panel igual muestra su salud.
2. En identity, sumar `<servicio>:stats_reader` a `SERVICE_CLIENT_DASHBOARD_ROLES`. Si tu `.env` fija esa
   variable, también hay que sumarlo ahí, porque el valor del `.env` reemplaza al del compose. Sin el rol,
   los indicadores del servicio dicen `error HTTP 403`.
3. Sumar `<servicio>=http://<servicio>:800N` a `DASHBOARD_SERVICIOS`. No hace falta tocar código.

## Tests

```bash
cd services/dashboard
uv run pytest
```

Los de `tests/integration` levantan la API con un transporte ASGI y servicios falsos: no necesitan Docker.
