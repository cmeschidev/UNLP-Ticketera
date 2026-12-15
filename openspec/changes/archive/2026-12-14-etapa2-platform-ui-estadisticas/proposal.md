## Why

Según `.scratch/dashboard-de-estado/spec.md`, cada servicio tiene un mini dashboard con su salud, sus
dependencias y sus métricas, con el mismo formato visual que el dashboard central. Hoy los componentes
que dibujan esos datos están dentro de `services/dashboard`:
- la tarjeta del servicio;
- los chips de dependencias;
- los números y las tablas;
- el formato de valores y horas.

Si cada mini dashboard los copia, el formato se desalinea con el primer ajuste. Este change los mueve a
`ticketera-ui` antes de que exista el primer mini dashboard (`etapa2-identity-mini-dashboard`).

## What Changes

- `ticketera-ui` suma el módulo `ticketera_ui.estadisticas`, que tiene:
  - las vistas serializables para Reflex (`ServicioVista`, `DependenciaVista`, `NumeroVista`,
    `TablaVista`);
  - el formato de valores y horas: miles con punto, decimales con coma, `—` sin valor y hora de
    Argentina;
  - `vista_de_estado(...)`, que arma la vista a partir de un `EstadoServicio` del contrato o de las
    partes que ya consultó el dashboard;
  - el componente `tarjeta_servicio(vista)`, la tarjeta que hoy dibuja el panel.
- `ticketera-ui` suma la dependencia `ticketera-estadisticas`.
- El dashboard usa esos componentes en lugar de los propios. Su página se ve igual que antes.
- Se actualiza el README de `ticketera-ui`.

## Capabilities

### New Capabilities
- `platform/statistics-ui`: cómo se muestra el estado de un servicio (salud, dependencias, números y
  tablas) en cualquier interfaz de tiketeAR, con el mismo formato en el dashboard central y en los mini
  dashboards.

### Modified Capabilities
<!-- Ninguna: el comportamiento visible del dashboard (dashboard/status-panel) no cambia. -->

## Impact

- **Etapa:** II, alcance adicional, que no figura en `docs/requerimientos.pdf`.
- **Código:**
  - `packages/ticketera-ui`: el módulo nuevo y sus tests;
  - `services/dashboard/dashboard/presentation/pages/panel.py`: usa el módulo y pierde sus componentes
    propios;
  - `uv.lock`.
- **API, base y configuración:** sin cambios.
- **Dependencias:** `ticketera-ui` pasa a depender de `ticketera-estadisticas`. El paquete del contrato
  solo depende de pydantic, así que no suma nada pesado a los servicios que ya usan `ticketera-ui`.
- **Ramas:** `feature/platform/...` desde `service/platform`.
- **Rollback:** revertir el commit. El dashboard vuelve a sus componentes propios.
