## Why

El administrador no tiene un lugar donde ver si tiketeAR está funcionando. Para saber si un servicio está
caído o si llega a su base y a Redis, hoy hay que mirar contenedor por contenedor. La spec
`.scratch/dashboard-de-estado/spec.md` define un dashboard central y pide empezar por el contrato
compartido de estadísticas: los servicios, el simulador de carga y los mini dashboards publican sus
números con ese formato.

## What Changes

- Paquete nuevo `packages/ticketera-estadisticas` con el contrato genérico, solo el formato y sin lógica
  de dominio:
  - servicio, versión, salud y momento del cálculo;
  - dependencias, con nombre, tipo y estado;
  - indicadores, que son números (con unidad y una nota opcional como "sin datos todavía") o tablas;
  - la ruta común (`GET /api/v1/estadisticas`) y la convención de roles: `<servicio>:stats_reader` para
    el token del dashboard, y `admin` o `<servicio>:admin` para las personas.
- Servicio nuevo `dashboard`. Es el N = 7, con interfaz Reflex en `:3007` y API en `:8007`, porque el 6
  ya lo usa `recommendations` en su rama. Tiene el esqueleto común (contenedor, `/health`, sesión de
  identity, assets y bitácora HTTP) y sin base propia: no guarda datos.
  - `GET /api/v1/panel` (solo `admin`) arma el estado de todos los servicios configurados:
    - consulta en paralelo, con un timeout corto por servicio, el `/health/ready` de cada uno para la salud y sus dependencias (base y Redis);
    - consulta `GET /api/v1/estadisticas` con su token de servicio para los indicadores;
    - consulta el `/readyz` de Mailpit.
  - Un servicio caído, lento o con un formato inválido aparece como no disponible con su motivo, sin
    frenar a los demás. Si un servicio todavía no publica estadísticas (404), su salud se muestra igual y
    sus indicadores dicen "todavía no publica estadísticas".
  - Caché en memoria de la última respuesta de cada servicio, por 25 s. `?refrescar=true` la saltea.
  - Página `/` (solo `admin`) que dibuja el panel sin conocer los dominios, se refresca cada 30 s y tiene
    un botón para refrescar.
  - Servicios por configuración (`DASHBOARD_SERVICIOS`): sumar uno no cambia código.
- Platform:
  - el servicio en el compose y su cliente de servicio en identity (`dashboard`, con los roles `<servicio>:stats_reader`);
  - `TICKETERA_DASHBOARD_UI_URL` pasa a `:3007` y la entrada "Dashboard" del menú queda habilitada;
  - el README.
- **Fuera de este change** (cada uno con su change, según la spec):
  - el endpoint de estadísticas, las métricas y el mini dashboard de cada servicio;
  - las métricas por owner y el dashboard del owner;
  - el estado del simulador.

## Capabilities

### New Capabilities
- `platform/service-statistics`: el contrato compartido de estadísticas y estado de un servicio, que
  cubre el formato, la validación, la ruta común y la autorización de quién lo lee.
- `dashboard/status-panel`: el panel central del administrador, que cubre:
  - la consulta a los servicios con timeout y caché;
  - los servicios no disponibles;
  - la API y la página;
  - el acceso solo para `admin`;
  - la configuración de los servicios.

### Modified Capabilities
(ninguna: la entrada "Dashboard" del menú ya está especificada en `platform/user-menu` y se habilita por
configuración)

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`.
- **Código:**
  - `packages/ticketera-estadisticas/` (nuevo);
  - `services/dashboard/` (nuevo);
  - `docker-compose.yml`, con el servicio `dashboard`, el cliente `SERVICE_CLIENT_DASHBOARD_*` en identity y la URL del menú;
  - `.env.example`, `README.md` y `ruff`/workspace.
- **Dependencias:** reusa `ticketera-auth` (sesión, `require_roles` y `ServiceTokenProvider`),
  `ticketera-ui`, `ticketera-assets`, `ticketera-logging` y `httpx`. Sin Redis ni base propia.
- **Otros servicios:** ninguno cambia su código. Identity suma un cliente de servicio por configuración.
  Los roles `<servicio>:stats_reader` todavía no los valida ningún endpoint, así que no habilitan nada
  hasta que cada servicio publique sus estadísticas.
- **Choque con `recommendations`:**
  - ese servicio usa `:3006`/`:8006` en su rama, de ahí que el dashboard pase a `:3007`/`:8007`;
  - su incorporación a `dev` tiene que sumar su propio `TICKETERA_RECOMMENDATIONS_*`, y el que llegue
    segundo resuelve el conflicto en el compose.
- **Rollback:** revertir el commit. Se van el servicio, el paquete y la configuración, y el menú vuelve a
  ocultar "Dashboard". No hay datos que migrar.
