## Why

En la verificación en Docker de `etapa2-identity-estadisticas`, se detuvo el Redis del compose. Identity
respondió bien: 200 con salud `degradado` y sus indicadores. Pero tardó unos 4 s, porque Docker demora en
resolver el nombre de un contenedor detenido, y el timeout de Redis no cubre ese paso. El dashboard corta
cada consulta a los 3 s, así que mostró a identity como no disponible por `timeout`. Lo mismo pasó antes
con sales detenido.

Además, el token de servicio se pide dentro del plazo de la primera consulta de estadísticas. Si identity
tarda en entregarlo, por ejemplo con Redis caído, ya que el limitador lo consulta, todos los indicadores
caen por `timeout` aunque los servicios estén bien.

## What Changes

- El timeout por servicio del dashboard pasa de 3 s a 6 s por defecto. Cambia en `settings.py`, el
  compose, `.env.example` y el README. Sigue configurable con `DASHBOARD_TIMEOUT_SEGUNDOS`.
- El token de servicio se pide antes de consultar las estadísticas, con su propio plazo,
  `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS` (10 s por defecto), que no se descuenta del plazo de cada servicio.
  - Si no llega a tiempo, los indicadores dicen `sin token de servicio` y la salud se muestra igual.
  - Pedidos simultáneos comparten el mismo pedido de token, como hasta ahora.
- Se actualizan el README del dashboard y el paso 26 del README raíz: con un servicio detenido, el motivo
  puede ser `timeout` o "error de conexión", y con Redis detenido, el servicio aparece `degradado`.

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `dashboard/status-panel`: el requisito "Servicios no disponibles" cambia el timeout por defecto a 6 s y
  separa el plazo del token de servicio.

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`. Ajusta el dashboard de
  `etapa2-platform-dashboard-central`.
- **Código:** `services/dashboard`:
  - `settings.py`;
  - `infrastructure/fuente_http.py`;
  - `container.py`;
  - sus tests.
- **Configuración:** una variable nueva, `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS`, y un nuevo valor por defecto
  para `DASHBOARD_TIMEOUT_SEGUNDOS` en el compose y en `.env.example`.
- **Sin cambios** en identity ni en los demás servicios, y sin migraciones.
- **Rollback:** revertir el commit. Vuelven los 3 s y el token dentro del plazo de cada consulta.
