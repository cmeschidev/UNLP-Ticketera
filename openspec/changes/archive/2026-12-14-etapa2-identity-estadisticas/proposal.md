## Why

El dashboard central ya muestra si identity está disponible y si llega a su base y a Redis. En cambio, los
indicadores de identity dicen "todavía no publica estadísticas", porque identity no publica la ruta común
`GET /api/v1/estadisticas`. Identity es el primero de los cinco servicios en publicarla: así el
administrador ve cuántas cuentas hay y con qué roles, y también lo que queda pendiente de procesar.

## What Changes

- Identity publica `GET /api/v1/estadisticas` con el contrato de `ticketera-estadisticas`:
  - servicio `identity`, la versión del paquete, la salud y el momento del cálculo;
  - las dependencias `postgres` y `redis`, con el mismo chequeo que `/health/ready`;
  - los indicadores:
    - usuarios activos e inactivos;
    - tabla de usuarios activos por rol;
    - solicitudes de roles pendientes;
    - eventos del outbox sin publicar.
- La ruta acepta el token de servicio con `identity:stats_reader` (el del dashboard) y los usuarios con
  `admin` o `identity:admin`. Sin token responde 401. Responde 403 a otro rol, a un token de servicio sin
  ese rol y a un usuario que solo tiene `identity:stats_reader`.
- Si la base no responde, devuelve 200 con salud `caido`, sus dependencias y sin indicadores. Si solo
  falla Redis, la salud es `degradado` y los indicadores se calculan igual.
- Identity suma la dependencia `ticketera-estadisticas`.
- Se actualizan el README de identity y el paso 26 del README raíz: el panel muestra los indicadores de
  identity.

## Capabilities

### New Capabilities
- `identity/service-statistics`: las estadísticas que publica identity (los indicadores, la salud según
  sus dependencias y quién las puede leer).

### Modified Capabilities
<!-- Ninguna: la ruta y el contrato comunes ya están en platform/service-statistics. -->

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`. Es el primer servicio que
  completa el panel de `etapa2-platform-dashboard-central`.
- **Código:** `services/identity`:
  - un caso de uso de estadísticas;
  - conteos nuevos en los repositorios SQL;
  - un router `estadisticas`;
  - la dependencia `ticketera-estadisticas` en su `pyproject.toml` y en `uv.lock`.
- **API:** una ruta nueva. Las demás no cambian.
- **Configuración:** ninguna. El compose ya da `identity:stats_reader` al cliente `dashboard`.
- **Base:** sin migraciones. Los conteos usan las tablas e índices existentes.
- **Ramas:** el change sale de `dev`, porque `service/identity` todavía no tiene `ticketera-estadisticas`.
  Antes del PR hace falta sincronizar `service/identity` con `dev`.
- **Rollback:** revertir el commit. El dashboard vuelve a mostrar "todavía no publica estadísticas" para
  identity. No hay datos que migrar.
