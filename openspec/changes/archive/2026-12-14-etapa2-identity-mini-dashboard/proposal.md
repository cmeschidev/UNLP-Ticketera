## Why

Identity ya publica sus estadísticas en `GET /api/v1/estadisticas` (`etapa2-identity-estadisticas`), pero
solo las ve el `admin` en el dashboard central. La spec del dashboard (`.scratch/dashboard-de-estado/spec.md`)
pide un mini dashboard por servicio para `admin` y `<servicio>:admin`. Así un `identity:admin` ve la salud,
las dependencias y los indicadores de identity sin acceso al panel central, que es solo para `admin`.

## What Changes

- Identity suma la página `/admin/estado`, para `admin` e `identity:admin`. Muestra:
  - la salud de identity;
  - sus dependencias (`postgres` y `redis`);
  - sus indicadores, con la tarjeta compartida de `ticketera_ui.estadisticas`, el mismo formato que el
    dashboard central;
  - la hora del cálculo y un botón "Refrescar".
- La página calcula el estado en el proceso con el mismo cálculo que el endpoint, sin llamarse por HTTP a
  sí misma. El cálculo que hoy arma la respuesta en el router pasa a una función que usan la ruta y la
  página.
- `/admin/usuarios` suma un link "Estado del servicio" junto al título. El menú de usuario no cambia.
- Se actualizan el README de identity y el paso 26 del README raíz.

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `identity/service-statistics`: suma la página de estado de identity y quién la puede ver. Los
  indicadores, la salud y la ruta no cambian.

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`.
- **Depende de:** `etapa2-platform-ui-estadisticas`, porque la tarjeta compartida tiene que estar en
  `dev` y `service/identity` tiene que sincronizarse con `dev` antes de empezar.
- **Código:** cambios en `services/identity`:
  - una página y su estado;
  - una función compartida que arma el `EstadoServicio`;
  - `chequear` recibe el contenedor en lugar del request;
  - el link en Usuarios;
  - la ruta en `identity.py`.
- **API, base y configuración:** sin cambios.
- **Rollback:** revertir el commit.
