# ticketera-ui

Menú de usuario, navegación y tarjeta de estado compartidos por las interfaces Reflex de tiketeAR. Cada servicio
**conserva su header** (links propios, buscador): empieza con `logo_inicio()` y termina con
`menu_usuario()`.

- Logo: link a la **entrada única**, `/events` de catalog, desde cualquier página.
- Sin sesión: un ícono de persona que lleva a la página de login de identity y vuelve a la página
  actual después de ingresar. Desde la entrada o la `/` de un servicio va sin `next`: después de
  ingresar, cada persona llega a su URL de inicio.
- Con sesión: el ícono resaltado y un menú con "Mis eventos" o "Mis entradas" según el rol, "Perfil" y
  "Cerrar sesión", más la sección "Servicios" para administradores.

El menú resuelve la sesión solo, al montarse: lee la cookie `access_token` en el backend del
servicio y la valida con el JWKS de identity. Nunca redirige: sin sesión válida, con un token de
servicio o con identity caído se muestra como visitante. Al navegador no llega el token.

## Incorporarlo en un servicio

1. `pyproject.toml` del servicio: dependencia del workspace (`uv add --package <servicio> ticketera-ui`).

   ```toml
   dependencies = ["ticketera-ui"]

   [tool.uv.sources]
   ticketera-ui = { workspace = true }
   ```

2. Header: el menú va al final, después de los elementos propios del servicio.

   ```python
   import reflex as rx
   from ticketera_ui import logo_inicio, menu_usuario


   def encabezado() -> rx.Component:
       return rx.el.header(
           logo_inicio(),
           rx.hstack(rx.link("Mis reservas", href="/mis-reservas", class_name="tk-link"), menu_usuario()),
           class_name="tk-encabezado",
       )
   ```

   No hace falta tocar los `on_load` de las páginas. El servicio no debe mostrar además sus propios
   "Mi cuenta", "Cerrar sesión", "Iniciar sesión" ni "Registrarse", ni links que el logo o el menú ya
   tienen ("Inicio", "Mis entradas"). El logo necesita el menú en la misma página: es quien carga su URL.

3. Raíz: la `/` del servicio lleva a la entrada, sin pedir sesión.

   ```python
   from ticketera_ui import RaizState, pagina_raiz

   app.add_page(pagina_raiz, route="/", title="tiketeAR", on_load=RaizState.on_load)
   ```

4. Estilos: las clases `tk-menu-usuario*` y `tk-logo*` están en `assets/styles/ticketera.css` (assets
   compartidos).

## URL de inicio

`url_inicio(roles, config)` es la única regla de destino por rol (pura, sin Reflex). La usa identity
después del login o de una renovación sin un `next` permitido. Vale la primera fila que corresponda:

| Rol | URL de inicio |
|---|---|
| `admin` o `identity:admin` | identity `/admin/usuarios` |
| `event_owner` | catalog `/owner/events`, o la entrada mientras `TICKETERA_MENU_MIS_EVENTOS` esté apagada |
| `customer` | sales `/mis-entradas` |
| cualquier otro caso | `url_entrada(config)`: catalog `/events` |

Los demás `<servicio>:admin` no tienen URL de inicio propia hasta que su servicio tenga una página de
administración que los acepte: se agrega como una fila de `PAGINAS_ADMINISTRACION`.

## Entradas

`entradas_menu(sesion, config)` es la regla pura (sin Reflex) que decide qué ve cada persona:

| Sección | Condición | Entrada | Destino |
|---|---|---|---|
| Servicios | `admin` o `identity:admin` | Usuarios | identity `/admin/usuarios` |
| Servicios | `admin` o `catalog:admin` | Catálogo | catalog `/events` |
| Servicios | `admin` | Pagos | payments `/simulador` |
| Servicios | `admin` | Notificaciones | notifications `/envios` |
| Servicios | (`admin` o `dashboard:admin`) y `TICKETERA_MENU_DASHBOARD` | Dashboard | dashboard `/` |
| propias | `event_owner` y `TICKETERA_MENU_MIS_EVENTOS` | Mis eventos | catalog `/owner/events` |
| propias | `customer` (identity no se lo deja tener a `admin` ni a `event_owner`) | Mis entradas | sales `/mis-entradas` |
| cuenta | con sesión | Perfil | identity `/cuenta` |
| cuenta | con sesión | Cerrar sesión | `POST` identity `/api/v1/auth/logout`, vuelve a la entrada |

Las secciones vacías no se muestran. Ventas no aparece hasta que sales tenga una página de administración. Mailpit y otras herramientas de desarrollo nunca aparecen.

## Variables

| Variable | Por defecto |
|---|---|
| `TICKETERA_IDENTITY_UI_URL` | `AUTH_IDENTITY_UI_URL` (`http://localhost:3001`) |
| `TICKETERA_CATALOG_UI_URL` | `http://localhost:3002` |
| `TICKETERA_SALES_UI_URL` | `http://localhost:3003` |
| `TICKETERA_PAYMENTS_UI_URL` | `http://localhost:3004` |
| `TICKETERA_NOTIFICATIONS_UI_URL` | `http://localhost:3005` |
| `TICKETERA_DASHBOARD_UI_URL` | `http://localhost:3006`; el compose la fija en `:3007`, donde corre el dashboard |
| `TICKETERA_MENU_DASHBOARD` | `false`; el compose la prende, porque el dashboard ya existe |
| `TICKETERA_MENU_MIS_EVENTOS` | `false`; el compose la prende, porque `/owner/events` de catalog ya existe |

Las URLs se leen en ejecución: cambiarlas no exige recompilar la interfaz. Los valores al compilar solo
se usan si el estado de la página no llega a cargar.

La URL pública de la API de identity (logout) sale de `AUTH_IDENTITY_PUBLIC_URL`.

## Tarjeta de estado de un servicio

`ticketera_ui.estadisticas` dibuja el estado de un servicio con el contrato de
[`ticketera-estadisticas`](../ticketera-estadisticas/README.md). Lo usan el dashboard central y los mini
dashboards de cada servicio, así un mismo estado se ve igual en todos. La tarjeta muestra:
- el nombre, la versión y la salud, o "no disponible" con su motivo;
- las dependencias con su estado;
- los números, con unidad y nota;
- las tablas;
- la hora de cada dato.

El módulo no conoce los dominios: un indicador nuevo se ve sin cambios acá.

| Función | Qué hace |
|---|---|
| `vista_de_estado(estado, obtenido_en=None)` | `ServicioVista` de un `EstadoServicio` calculado en el proceso (mini dashboard): siempre disponible |
| `vista_de_indicadores(indicadores)` | números y tablas ya formateados, para quien arma su `ServicioVista` (el dashboard, con sus dos consultas) |
| `tarjeta_servicio(var)` | el componente, a partir de un `rx.Var` de `ServicioVista` |
| `formatear(valor)` / `hora(momento)` | `1.234.567`, `1.234,50`, `—` sin valor. La hora es `HH:MM:SS` de Argentina (UTC−3) |

Un mini dashboard:

```python
import reflex as rx
from ticketera_ui.estadisticas import ServicioVista, tarjeta_servicio, vista_de_estado


class EstadoState(rx.State):
    servicio: ServicioVista = ServicioVista()

    @rx.event
    async def on_load(self):
        self.servicio = vista_de_estado(await calcular_estado())  # el mismo cálculo que el endpoint


def estado_page() -> rx.Component:
    return tarjeta_servicio(EstadoState.servicio)
```

El módulo no se reexporta desde `ticketera_ui`: las páginas que no muestran estadísticas no cargan el
contrato.

## Tests

```bash
cd packages/ticketera-ui && uv run pytest
```
