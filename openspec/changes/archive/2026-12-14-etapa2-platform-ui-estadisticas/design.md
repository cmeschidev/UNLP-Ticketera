## Context

- `services/dashboard/dashboard/presentation/pages/panel.py` tiene todo lo que dibuja el panel:
  - las vistas (`ServicioVista`, `DependenciaVista`, `NumeroVista`, `TablaVista`);
  - `formatear`, `hora` y `vista_de_servicios(panel)`, que pasa de `Panel` a las vistas;
  - los componentes `_tarjeta`, `_numero`, `_tabla` y `_chip_dependencia`;
  - el estado de la página (`PanelState`) y su refresco.
- La vista de un servicio junta dos consultas del dashboard: `/health/ready` (disponible, salud, motivo)
  y las estadísticas (versión, indicadores, motivo de los indicadores). Un mini dashboard, en cambio,
  calcula su propio `EstadoServicio` en el proceso y siempre está "disponible".
- `ticketera-ui` ya es el lugar de lo visual compartido (menú, logo, página raíz) y depende de Reflex.

## Goals / Non-Goals

**Goals:**
- Un único lugar para la tarjeta de estado y el formato de sus valores.
- El dashboard se ve exactamente igual que antes.
- Un mini dashboard arma su tarjeta con una llamada, a partir de su `EstadoServicio`.

**Non-Goals:**
- El estado de la página (`PanelState`), el refresco cada 30 s y el encabezado del panel: siguen en el
  dashboard.
- Cambios visuales en la tarjeta.
- Los mini dashboards: cada uno tiene su change.

## Decisions

### 1. Módulo `ticketera_ui.estadisticas`

Se mueven tal cual desde `panel.py`:
- `DependenciaVista`, `NumeroVista`, `TablaVista` y `ServicioVista`, como dataclasses, porque Reflex las
  serializa en el estado;
- `formatear(valor)` y `hora(momento)`, con `ARGENTINA = UTC−3`;
- `tarjeta_servicio(s)`, que es el antiguo `_tarjeta` con `_numero`, `_tabla` y `_chip_dependencia`
  como funciones privadas del módulo.

Constructores nuevos:
- `vista_de_indicadores(indicadores) -> (numeros, tablas)`, que separa números y tablas y los formatea;
- `vista_de_estado(estado: EstadoServicio, *, obtenido_en: datetime | None = None) -> ServicioVista`,
  para un mini dashboard. Queda disponible, con la salud, la versión, las dependencias y los indicadores
  del estado. Las dos horas son `obtenido_en`, o `estado.calculado_en` si no se pasa.

El dashboard sigue armando su `ServicioVista` con su lógica de dos consultas (`vista_de_servicios`), pero
usa `vista_de_indicadores` y los tipos del módulo. Así la regla "las dependencias de salud más las del
contrato sin repetir" queda en su dominio, donde está hoy.

### 2. Exportación

`ticketera_ui/__init__.py` no reexporta el módulo. Se importa como `from ticketera_ui.estadisticas
import ...`, así las páginas que no muestran estadísticas no cargan el contrato.

### 3. Tests

- `packages/ticketera-ui/tests/unit/test_estadisticas.py`:
  - `formatear` con los casos de la spec;
  - `hora` en UTC−3;
  - `vista_de_estado` con números, tablas, dependencias y `obtenido_en` ausente o presente;
  - `tarjeta_servicio` compila con una vista (`rx.Var` de `ServicioVista`), igual que los tests de
    componentes del menú.
- Los tests del dashboard siguen pasando sin cambios en sus aserciones. Lo que importaba
  `formatear` o `hora` desde `panel.py` pasa a importarlo desde `ticketera_ui.estadisticas`.

## Risks / Trade-offs

- **`ticketera-ui` depende del contrato:** cualquier cambio de formato del contrato obliga a revisar la
  tarjeta. Es lo que se busca: un solo lugar.
- **Diferencia visual entre el antes y el después:** se mitiga con un movimiento literal del código y una
  verificación visual del panel en Docker.
