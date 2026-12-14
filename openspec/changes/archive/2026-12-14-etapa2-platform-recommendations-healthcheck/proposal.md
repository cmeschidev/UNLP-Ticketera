## Why

`docker compose up --build --wait` termina con código 1 en `service/platform` y en `dev`, porque el
contenedor `recommendations` nunca queda `healthy`. Su healthcheck en el compose consulta
`http://localhost:8006/api/v1/health`, pero el servicio expone `/health` y `/health/ready`, así que cada
chequeo recibe 404. Esto incumple el requisito "Arranque completo con un solo comando" de
`platform/local-deployment`. Lo encontró la verificación en Docker de `etapa2-identity-estadisticas`.

Además, el dashboard central no muestra `recommendations`: no está en su lista de servicios por defecto, y
el cliente de servicio `dashboard` no tiene `recommendations:stats_reader`.

## What Changes

- El healthcheck de `recommendations` en `docker-compose.yml` pasa a
  `curl -fsS http://localhost:8006/health/ready`, como el de los demás servicios. La imagen ya trae
  `curl`.
- `recommendations` se suma al panel del dashboard:
  - `DASHBOARD_SERVICIOS` incluye `recommendations=http://recommendations:8006` en el compose, en
    `.env.example` y en el valor por defecto del dashboard;
  - el cliente `dashboard` de identity suma `recommendations:stats_reader` en el compose y en
    `.env.example`.

  Mientras `recommendations` no publique `GET /api/v1/estadisticas`, el panel muestra su salud y la base,
  con "todavía no publica estadísticas".
- Se actualizan el README del dashboard y el paso 26 del README raíz: seis servicios.

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `dashboard/status-panel`: el panel del compose incluye a todos los servicios del sistema, también
  `recommendations`.

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`. Corrige la integración
  de `recommendations` en el compose y completa el panel de `etapa2-platform-dashboard-central`.
- **Archivos:**
  - `docker-compose.yml`: el healthcheck de `recommendations`, `DASHBOARD_SERVICIOS` y los roles del
    cliente `dashboard`;
  - `.env.example`;
  - `services/dashboard/dashboard/settings.py` y sus tests;
  - READMEs.
- **Sin cambios** en el código de `recommendations` ni de identity, y sin migraciones.
- **Despliegue:** identity sincroniza los roles del cliente `dashboard` al arrancar. Con el `.env` de cada
  persona, hay que sumar el rol a mano si se fijó `SERVICE_CLIENT_DASHBOARD_ROLES`.
- **Rollback:** revertir el commit. `recommendations` vuelve a quedar `unhealthy` y sale del panel.
