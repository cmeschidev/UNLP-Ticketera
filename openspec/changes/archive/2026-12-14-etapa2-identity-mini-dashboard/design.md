## Context

- `identity/presentation/api/estadisticas.py` hace dos cosas dentro del handler de la ruta: autoriza
  (`lector_de_estadisticas`) y arma el `EstadoServicio`. Para armarlo usa `chequear(request)` y, si la
  base responde, `ConsultarEstadisticas`.
- `api/dependencias.py`: `db_ok(request)`, `redis_ok(request)` y `chequear(request)` usan
  `request.app.state.container`.
- Las páginas de administración usan:
  - `revisar_sesion(state, ADMINISTRADORES)` de `pages/common.py`, que maneja la redirección al login,
    `forbidden` y `unavailable`;
  - `pagina(...)` y `aviso(...)` para el marco común.
- `ticketera_ui.estadisticas` (de `etapa2-platform-ui-estadisticas`) tiene `vista_de_estado` y
  `tarjeta_servicio`.

## Goals / Non-Goals

**Goals:**
- Un único cálculo del estado de identity para la ruta y la página.
- Una página con el mismo formato que el panel central, para `admin` e `identity:admin`.

**Non-Goals:**
- Refresco automático: el panel central lo tiene, pero acá basta el botón. Se puede sumar después.
- Una entrada en el menú de usuario: se llega desde Usuarios.
- Los mini dashboards de los demás servicios.

## Decisions

### 1. Cálculo compartido

`presentation/estado.py`:

```python
async def estado_de_identity(container: Container) -> EstadoServicio
```

Contiene lo que hoy hace el cuerpo de la ruta:
1. chequea la base y Redis en paralelo;
2. calcula los indicadores si la base responde;
3. arma la salud y las dependencias.

La ruta queda en `return await estado_de_identity(request.app.state.container)`. Para eso, `db_ok`,
`redis_ok` y `chequear` reciben el `Container` en lugar del `Request`. `/health/ready` les pasa
`request.app.state.container`.

### 2. Página `/admin/estado`

- `pages/admin_estado.py`, con `AdminEstadoState`:
  - `on_load` revisa la sesión con `revisar_sesion(self, ADMINISTRADORES)` (`admin` e `identity:admin`)
    y, si alcanza, calcula;
  - `refrescar` vuelve a calcular, con un indicador de carga y sin pedidos simultáneos;
  - guarda `servicio: ServicioVista` (`vista_de_estado(estado)`) y los flags `no_autorizado`,
    `no_disponible` y `cargado`, como las otras páginas de administración.
- Componentes: `pagina(...)` con el título "Estado de identity", el botón "Refrescar" y
  `tarjeta_servicio(AdminEstadoState.servicio)`.
- El cálculo usa `container_module.get_container()`, el mismo contenedor que la API. No hace HTTP.
- La ruta se registra en `identity.py` con `on_load=AdminEstadoState.on_load`.

### 3. Link desde Usuarios

En `_listado()` de `admin_usuarios.py`, junto al heading "Usuarios", va un `rx.link("Estado del
servicio", href="/admin/estado")`. Aparece para quien ya ve Usuarios (`admin` e `identity:admin`), que son
los mismos que ven la página nueva.

### 4. Tests

- Unitarios: la página compila. `AdminEstadoState` se prueba con el contenedor de prueba y los fakes:
  - con `identity:admin` carga la vista;
  - con `customer` queda `no_autorizado` sin vista;
  - sin sesión redirige al login.

  `estado_de_identity` con la base o Redis caídos, con fakes de los chequeos.
- Integración: siguen pasando los tests de la ruta (`test_api_estadisticas.py`) y de salud, sin cambios
  en sus aserciones.

## Risks / Trade-offs

- **Cálculo en cada carga:** cada vez que se abre la página o se aprieta "Refrescar" se corren los conteos.
  Lo usan pocos administradores, y son consultas baratas.
- **Orden de los PRs:** este change necesita `ticketera_ui.estadisticas` en `service/identity`. El orden
  es este:
  1. `etapa2-platform-ui-estadisticas` llega a `dev`;
  2. un PR sincroniza `service/identity` con `dev`;
  3. se abre este change.
