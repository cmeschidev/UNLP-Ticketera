## Why

El dashboard central muestra si notifications está disponible y si llega a su base y a Redis, pero sus
indicadores dicen "todavía no publica estadísticas": notifications no publica la ruta común
`GET /api/v1/estadisticas`. Es el servicio que más conviene vigilar desde el panel. Si el SMTP se cae, los
mails se acumulan en la cola sin que nadie lo note hasta que un cliente reclama por la confirmación de su
compra o por el link para recuperar su contraseña.

## What Changes

- Notifications publica `GET /api/v1/estadisticas` con el contrato de `ticketera-estadisticas`:
  - el servicio `notifications`, la versión del paquete, la salud y el momento del cálculo;
  - las dependencias:
    - `postgres` y `redis`, con el mismo chequeo que `/health/ready`;
    - `smtp`, `sms` e `identity` (el directorio de contactos), según el estado de su circuit breaker;
  - los indicadores:
    - envíos pendientes en la cola;
    - antigüedad del pendiente más antiguo, en minutos;
    - envíos enviados y fallidos entre los creados en las últimas 24 h;
    - una tabla por canal (`email`, `sms`) con pendientes, enviados y fallidos.
- La ruta acepta el token de servicio con `notifications:stats_reader` (el del dashboard) y a los usuarios
  con `admin` o `notifications:admin`. Sin token responde 401. Responde 403 en estos casos:
  - un usuario sin esos roles;
  - un token de servicio sin `notifications:stats_reader`;
  - un usuario que solo tiene `notifications:stats_reader`.
- La salud se calcula así:
  - con la base caída: `caido`, sin indicadores y con respuesta 200;
  - con Redis caído o algún circuito abierto: `degradado`, con los indicadores;
  - con todo disponible: `ok`.
- Notifications suma la dependencia `ticketera-estadisticas`.
- Se actualizan el README de notifications y el paso 26 del README raíz: el panel muestra los indicadores
  de notifications.

## Capabilities

### New Capabilities
- `notifications/service-statistics`: las estadísticas que publica notifications. Define los indicadores
  de la cola y de los envíos, la salud según la base, Redis y los circuitos, y quién las puede leer.

### Modified Capabilities
<!-- Ninguna: la ruta y el contrato comunes ya están en platform/service-statistics. -->

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`. Es el segundo servicio
  que completa el panel de `etapa2-platform-dashboard-central`, después de identity.
- **Código:** cambios en `services/notifications`:
  - un caso de uso de estadísticas;
  - conteos nuevos en `SqlNotificaciones`;
  - un router `estadisticas`;
  - el estado de los breakers, que se lee desde la presentación;
  - la dependencia `ticketera-estadisticas` en su `pyproject.toml` y en `uv.lock`.
- **API:** una ruta nueva. Las demás no cambian.
- **Configuración:** ninguna. El compose ya le da `notifications:stats_reader` al cliente `dashboard`.
- **Base:** sin migraciones. Los conteos usan los índices `ix_notificacion_entrega` (estado) e
  `ix_notificacion_creada`.
- **Ramas:** el change sale de `dev`. `service/notifications` ya está contenida en `dev` pero no tiene
  `ticketera-estadisticas`, así que antes del PR hace falta sincronizarla con `dev`.
- **Rollback:** revertir el commit. El dashboard vuelve a mostrar "todavía no publica estadísticas" para
  notifications.
