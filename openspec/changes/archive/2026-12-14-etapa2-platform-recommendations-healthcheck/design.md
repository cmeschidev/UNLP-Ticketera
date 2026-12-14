## Context

- Los servicios del compose usan como healthcheck `curl -fsS http://localhost:800N/health/ready`.
  `recommendations` usa `python -c "urllib.request.urlopen('http://localhost:8006/api/v1/health')"`,
  una ruta que no existe. Su `/health/ready` responde `ReadyOut{status, database}` (sin `redis`), con
  200 o 503.
- El contenedor tiene `curl`: lo instala su Dockerfile para el healthcheck.
- El dashboard toma los servicios de `DASHBOARD_SERVICIOS`, o de `SERVICIOS_POR_DEFECTO` si la variable
  falta. Las dependencias del panel salen de las claves booleanas `database` y `redis` que encuentre en el
  cuerpo. Sumar un servicio no requiere código.
- Identity sincroniza al arrancar los roles de cada cliente de servicio desde
  `SERVICE_CLIENT_<ID>_ROLES` y valida que cada rol cumpla `^[a-z0-9_]+:[a-z0-9_]+$`.

## Goals / Non-Goals

**Goals:**
- Que `docker compose up --build --wait` termine con éxito, con todos los contenedores `healthy`.
- Que el panel muestre los seis servicios sin tocar el código de `recommendations`.

**Non-Goals:**
- Que `recommendations` publique `GET /api/v1/estadisticas`: lo hace su propio change.
- Agregar `redis` al `/health/ready` de `recommendations`.
- Cambiar el mapeo de puertos de su interfaz (`3006:3000`).

## Decisions

### 1. Healthcheck por `/health/ready` con `curl`

Usar la misma forma que los demás servicios: `["CMD", "curl", "-fsS", "http://localhost:8006/health/ready"]`.
Se mantienen el intervalo, el timeout y los reintentos que ya tenía. `/health/ready` controla la base, que
es lo que necesitan sus dependientes, mientras que `/health` solo diría que el proceso responde.

**Alternativa descartada:** cambiar la ruta del servicio a `/api/v1/health`, porque rompería la convención
común y el chequeo del dashboard.

### 2. Recommendations en el panel por configuración

- En `settings.py`, `SERVICIOS_POR_DEFECTO` suma `recommendations=http://recommendations:8006`.
- En el compose y en `.env.example`, `DASHBOARD_SERVICIOS` hace lo mismo.
- `SERVICE_CLIENT_DASHBOARD_ROLES` suma `recommendations:stats_reader`.

El panel muestra `postgres` desde `database`, y sin `redis` porque esa clave no viene. Los indicadores
dicen "todavía no publica estadísticas" (404) hasta que el servicio publique la ruta.

### 3. Contratos, roles y compose

- **Contratos:** ninguno nuevo. Es la consulta sync dashboard → recommendations de siempre
  (`/health/ready` y `GET /api/v1/estadisticas`). Si recommendations falla, el panel lo muestra no
  disponible con su motivo y sigue con los demás.
- **Roles:** el panel sigue siendo solo para `admin`. El token del dashboard suma
  `recommendations:stats_reader`.
- **Caché:** la misma de 25 s por servicio y consulta, sin cambios.
- **Compose:** sin contenedores ni puertos nuevos. Cambian el healthcheck de `recommendations` y dos
  variables.

## Risks / Trade-offs

- **`.env` locales con roles fijos:** quien haya copiado `SERVICE_CLIENT_DASHBOARD_ROLES` a su `.env` no
  recibe el rol nuevo. El README lo menciona. Sin el rol, los indicadores de `recommendations` dicen 403,
  y como hoy recommendations responde 404, no cambia nada visible.
- **Dependientes de `recommendations`:** si algún servicio pasara a depender de que `recommendations`
  esté sano, ahora va a esperar de verdad a su base. Es el comportamiento buscado.
