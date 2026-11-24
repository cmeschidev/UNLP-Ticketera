# ticketera-ui

Menú de usuario compartido por las interfaces Reflex de tiketeAR. Cada servicio **conserva su
header** (logo, links propios, buscador) y agrega el menú como último elemento.

- Sin sesión: un ícono de persona que despliega el login de identity (formulario nativo que vuelve a
  la página actual) y el link "Registrarse".
- Con sesión: el ícono resaltado y un menú con el email, las entradas del rol, la sección
  "Servicios" para administradores, "Perfil" y "Cerrar sesión".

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
   from ticketera_ui import menu_usuario


   def encabezado() -> rx.Component:
       return rx.el.header(
           rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
           rx.hstack(rx.link("Mis entradas", href="/mis-entradas", class_name="tk-link"), menu_usuario()),
           class_name="tk-encabezado",
       )
   ```

   No hace falta tocar los `on_load` de las páginas. El servicio no debe mostrar además sus propios
   "Mi cuenta", "Cerrar sesión", "Ingresar" ni "Registrarse".

3. Estilos: las clases `tk-menu-usuario*` están en `assets/styles/ticketera.css` (assets compartidos).

## Entradas

`entradas_menu(sesion, config)` es la regla pura (sin Reflex) que decide qué ve cada persona:

| Sección | Condición | Entrada | Destino |
|---|---|---|---|
| usuario | email en el token | "Sesión iniciada como &lt;email&gt;" | (texto) |
| rol | `customer` | Mis entradas | sales `/mis-entradas` |
| rol | `event_owner` y `TICKETERA_MENU_MIS_EVENTOS` | Mis eventos | catalog `/owner/events` |
| rol | `event_owner` | Mi saldo | payments `/owner/saldo` |
| Servicios | `admin` o `identity:admin` | Identity | identity `/admin/usuarios` |
| Servicios | `admin` o `catalog:admin` | Catálogo | catalog `/` |
| Servicios | `admin` o `sales:admin` | Ventas | sales `/` |
| Servicios | `admin` o `payments:admin` | Pagos | payments `/simulador` |
| Servicios | `admin` o `notifications:admin` | Notificaciones | notifications `/envios` |
| Servicios | (`admin` o `dashboard:admin`) y `TICKETERA_MENU_DASHBOARD` | Dashboard | dashboard `/` |
| cuenta | con sesión | Perfil | identity `/cuenta` |
| cuenta | con sesión | Cerrar sesión | `POST` identity `/api/v1/auth/logout` |

Las secciones vacías no se muestran. Mailpit y otras herramientas de desarrollo nunca aparecen.

## Variables

| Variable | Por defecto |
|---|---|
| `TICKETERA_IDENTITY_UI_URL` | `AUTH_IDENTITY_UI_URL` (`http://localhost:3001`) |
| `TICKETERA_CATALOG_UI_URL` | `http://localhost:3002` |
| `TICKETERA_SALES_UI_URL` | `http://localhost:3003` |
| `TICKETERA_PAYMENTS_UI_URL` | `http://localhost:3004` |
| `TICKETERA_NOTIFICATIONS_UI_URL` | `http://localhost:3005` |
| `TICKETERA_DASHBOARD_UI_URL` | `http://localhost:3006` |
| `TICKETERA_MENU_MIS_EVENTOS` | `false` (habilitar cuando exista la gestión de eventos de catalog) |
| `TICKETERA_MENU_DASHBOARD` | `false` (habilitar cuando exista el dashboard) |

La URL pública de la API de identity (login y logout) sale de `AUTH_IDENTITY_PUBLIC_URL`.

## Tests

```bash
cd packages/ticketera-ui && uv run pytest
```
