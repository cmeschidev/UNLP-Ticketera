# Tasks

## 1. platform: `ticketera-auth` (email opcional)

- [x] 1.1 Agregar `email: str = ""` a `Principal` y llenarlo en `TokenValidator` solo cuando el claim `email` es un string no vacío (cualquier otro valor lo deja vacío sin rechazar el token). Escribir tests unitarios con `issue_token`: token con email, sin email, con email numérico o lista, y token de servicio. Verificar con `uv run pytest packages/ticketera-auth`

## 2. platform: paquete `ticketera-ui` — regla y configuración (sin Reflex)

- [x] 2.1 Crear `packages/ticketera-ui/` (proyecto uv del workspace, módulo `ticketera_ui`, `README.md`, dependencias `reflex` con la misma versión fijada que los servicios y `ticketera-auth`) y agregarlo al `uv.lock`. Verificar con `uv sync --locked` y `uv run python -c "import ticketera_ui"`
- [x] 2.2 Implementar `MenuConfig.from_env()`: `TICKETERA_<SERVICIO>_UI_URL` para identity, catalog, sales, payments, notifications y dashboard con sus valores por defecto `http://localhost:300N` (la de identity toma por defecto `AUTH_IDENTITY_UI_URL`), la URL pública de la API de identity desde `AuthConfig` y las marcas `TICKETERA_MENU_MIS_EVENTOS` y `TICKETERA_MENU_DASHBOARD` (`false` por defecto). Escribir tests unitarios de valores por defecto, valores configurados, barra final en la URL y marcas inválidas. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 2.3 Implementar la regla pura `entradas_menu(sesion, config)` con las secciones y destinos de la tabla D4 del diseño. Escribir tests unitarios por combinación: visitante; `customer`; `event_owner` con y sin la marca de "Mis eventos"; `admin`; `sales:admin` solo; `admin` con `event_owner`; usuario sin roles de negocio; sin email; "Dashboard" con y sin marca; URLs configuradas; orden de secciones; secciones vacías omitidas; Mailpit nunca aparece. Verificar con `uv run pytest packages/ticketera-ui`

## 3. platform: paquete `ticketera-ui` — estado y componente (Reflex)

- [x] 3.1 Implementar `MenuUsuarioState` con el handler `cargar` (lee la cookie de `router.headers.cookie`, valida con un `TokenValidator` perezoso por proceso sobre `JwksKeyProvider.from_config`, guarda `con_sesion`, `email`, `roles` y `pagina_actual`, y nunca el token). Escribir tests unitarios con claves de prueba de `ticketera_auth.testing`: sesión válida, sin cookie, token vencido, token de servicio en la cookie, claves no disponibles (excepción del proveedor) y que el estado serializado no contiene el token. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 3.2 Implementar `menu_usuario()`: `rx.icon_button` con `circle-user` y `aria_label` "Cuenta" (acento con sesión, neutro sin sesión), `rx.popover` con el formulario nativo de login (`email`, `password`, `next` oculto) y el link "Registrarse" sin sesión, y `rx.menu` con las secciones de `entradas_menu` y el formulario nativo de logout con sesión, todo disparado por `on_mount`. Escribir tests que compilan el componente a JSX y verifican el nombre accesible, la acción de login con `next`, el link de registro, la acción de logout y los separadores. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 3.3 Documentar en `packages/ticketera-ui/README.md` cómo incorporar el menú en el header de un servicio (dependencia, una línea en el header, variables) y la regla de entradas. Verificar que los ejemplos coinciden con la API del paquete

## 4. identity: presentación

- [x] 4.1 Agregar `ticketera-ui` a identity, cambiar `barra()` para que termine con `menu_usuario()` y quitar "Mi cuenta" y el botón de logout de `cuenta` y `admin/usuarios`; login y registro también muestran el menú. Ajustar los tests de páginas de identity para que verifiquen el menú y que no quedan links de sesión propios. Verificar con `uv run pytest services/identity/tests/unit`

## 5. catalog: presentación

- [x] 5.1 Agregar `ticketera-ui` a catalog y reemplazar en el header del inicio y del listado de eventos "Mi cuenta", el logout, `encabezado_visitante` y `encabezado_sesion` por `menu_usuario()`, quitando `EventosState.con_sesion` si no tiene otro uso. Ajustar `test_pages_eventos` (visitante y con sesión) para verificar el menú, el logo y la ausencia de links de sesión propios. Verificar con `uv run pytest services/catalog/tests/unit`

## 6. sales: presentación

- [x] 6.1 Agregar `ticketera-ui` a sales y sumar `menu_usuario()` al final de los dos headers (inicio, y el de evento, reservas, compra, mis entradas y entrada), conservando el logo y "Mis entradas", y quitando "Mi cuenta" y el logout del inicio. Escribir tests que compilan ambos headers y verifican el logo, "Mis entradas" y el menú. Verificar con `uv run pytest services/sales/tests/unit`

## 7. payments: presentación

- [x] 7.1 Agregar `ticketera-ui` a payments y reemplazar en su header "Mi cuenta" y el logout por `menu_usuario()`, y sumarlo a los headers de checkout, saldo del owner y simulador. Escribir un test que compila el header y verifica el logo y el menú sin links de sesión propios. Verificar con `uv run pytest services/payments/tests/unit`

## 8. notifications: presentación

- [x] 8.1 Agregar `ticketera-ui` a notifications y reemplazar en el header del inicio y de `/envios` "Mi cuenta" y el logout por `menu_usuario()`. Escribir un test que compila el header y verifica el logo y el menú. Verificar con `uv run pytest services/notifications/tests/unit`

## 9. platform: compose, documentación y mockup

- [x] 9.1 Definir en `docker-compose.yml` las variables `TICKETERA_*_UI_URL` (desde los `*_UI_PORT` existentes) y las marcas del menú con un ancla YAML, y pasarlas a identity, catalog, sales, payments y notifications; documentarlas en `.env.example`. Verificar con `docker compose config --quiet` y que cada servicio con interfaz las recibe en `docker compose config`
- [x] 9.2 Crear el mockup `docs/mockups/platform/menu-usuario.svg` con el menú en sus tres estados dentro del header de un servicio (visitante con el login desplegado, cliente y administrador con "Servicios") y actualizar el `README.md` ("Cómo levantar y verificar": paso del menú de usuario y variables). Verificar que los enlaces apuntan a archivos existentes
- [x] 9.3 Agregar la entrada del change en `docs/bitacora.md`. Verificar que tiene fecha, nombre, etapa, resumen, decisiones y problemas

## 10. Verificación

- [x] 10.1 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar en el navegador:
  - en cada interfaz (identity :3001, catalog :3002, sales :3003, payments :3004, notifications :3005) el header conserva sus elementos propios y termina con el ícono de persona;
  - como visitante en la página de un evento de sales, el login desde el menú con `cliente@ticketera.local` vuelve a la misma página con el ícono resaltado; con una contraseña incorrecta se llega al login de identity con el error;
  - el cliente ve "Mis entradas", "Perfil" y "Cerrar sesión"; el owner ve "Mi saldo" y no "Mis eventos"; el admin ve "Servicios" con Identity, Catálogo, Ventas, Pagos y Notificaciones, cada una lleva a su destino;
  - el menú se abre con Enter, se recorre con el teclado y se cierra con Escape y con click afuera;
  - con identity detenido (`docker compose stop identity`), el listado de catalog se muestra con el menú como visitante;
  - "Cerrar sesión" lleva al login de identity y el menú vuelve a visitante.
- [x] 10.2 Ejecutar `uv run pytest` en `packages/ticketera-auth`, `packages/ticketera-ui` y en cada servicio tocado, `uv run ruff check .`, `uv run ruff format --check .`, `openspec validate etapa1-platform-menu-usuario --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Archivar el change y abrir el PR de `feature/platform/etapa1-platform-menu-usuario` contra `service/platform`.
- Proponer `etapa1-identity-email-en-token` para que identity emita el claim `email`.
- Cuando existan la gestión de eventos de catalog y el dashboard, habilitar `TICKETERA_MENU_MIS_EVENTOS` y `TICKETERA_MENU_DASHBOARD` en compose.
