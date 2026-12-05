# Tasks

Etapa 1 (Core). Branch: `feature/platform/etapa1-platform-navegacion`, con `dev` al día antes de empezar.

## 1. platform: `ticketera-ui` — reglas puras

- [x] 1.1 Agregar `mis_eventos_disponible` a `MenuConfig` (`TICKETERA_MENU_MIS_EVENTOS`, `false` por defecto) con tests de valor por defecto, activada y valor inválido. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 1.2 Implementar `url_entrada(config)` y `url_inicio(roles, config)` sobre la tabla de páginas de administración de D1. Escribir la matriz completa de tests: cada rol solo, `admin` con otros, `event_owner` con `customer` con la marca encendida y apagada, `identity:admin` y cada uno de los demás `<servicio>:admin` (solos, con `customer` y con `event_owner`), sin roles y URLs configuradas. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 1.3 Cambiar `entradas_menu`: "Mis eventos" y "Mis entradas" según el rol, Catálogo a `/events`, sin Ventas, Pagos y Notificaciones solo para `admin`, y sección omitida si queda vacía; `url_logout` a la entrada. Actualizar los tests por combinación y de orden. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 1.4 Cambiar `url_login` para omitir `next` en `/events` de catalog y en la `/` de cada interfaz (D5). Tests: con query, con barra final, con URL configurada con prefijo, `/events` de otro servicio, evento de sales, login y registro. Verificar con `uv run pytest packages/ticketera-ui`

## 2. platform: `ticketera-ui` — componentes

- [x] 2.1 Implementar `logo_inicio()` con `entrada_url` en `MenuUsuarioState` (valor por defecto al compilar, actualizado en `cargar`). Tests del render (link, nombre accesible, imagen) y del estado con URL configurada. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 2.2 Implementar `pagina_raiz()` y `RaizState.on_load` (D4). Tests: redirige a la entrada sin cookie, con cookie válida, vencida y con identity no disponible, sin consultar el JWKS; el render tiene el link de respaldo. Verificar con `uv run pytest packages/ticketera-ui`
- [x] 2.3 Actualizar `packages/ticketera-ui/README.md`: logo, raíz, regla de inicio, tabla de entradas y variable nueva. Verificar que los ejemplos coinciden con la API del paquete

## 3. platform: `ticketera-auth`

- [x] 3.1 Agregar `sesion=requerida` a la URL de login de `resolve_page_session` y ajustar sus tests y los de los servicios que comparan esa URL. Verificar con `uv run pytest packages/ticketera-auth` y los tests unitarios de los cinco servicios

## 4. identity

- [x] 4.1 Aplicación: agregar `roles` a `SesionEmitida` en `IniciarSesion` y `RenovarSesion`, sin que aparezcan tokens en su `repr`. Tests unitarios de los dos casos. Verificar con `uv run pytest services/identity/tests/unit`
- [x] 4.2 API: usar `url_inicio` en `login/form` y `refresh`, la entrada en `logout`, y `sesion=requerida` en la renovación fallida; actualizar las descripciones de OpenAPI. Tests de integración: login sin `next` de admin, cliente, owner (marca encendida y apagada) y usuario sin destino; `next` permitido, de otro origen y `javascript:`; renovación sin `next` y sin sesión; logout con `next` permitido, externo y repetido. Verificar con `uv run pytest services/identity`
- [x] 4.3 Páginas: `/login` con sesión vigente (D3), `next` conservado entre login y registro, `/` con `pagina_raiz`, logo en `barra()`, logout de `/cuenta` y su link a "Mis entradas". Tests de State y de render: sesión vigente con `next` permitido, externo y sin `next`; `sesion=requerida`, `error` y `registrado`; token vencido y de servicio; registro con y sin `next`, con caracteres especiales; link de `/cuenta` por combinación de roles. Verificar con `uv run pytest services/identity/tests/unit`

## 5. catalog y sales

- [x] 5.1 catalog: header de `/events` (D6), sin consultar entradas a sales, `/` con `pagina_raiz` y sin `inicio.py`. Actualizar los tests del encabezado (visitante, cliente con y sin reservas, admin, sales caído) y reemplazar los de la página inicial. Verificar con `uv run pytest services/catalog/tests/unit`
- [x] 5.2 sales: header con `logo_inicio()`, "Mis reservas" y menú, sin `tiene_entradas` ni `siguiente` en las seis páginas que lo usan; `/` con `pagina_raiz` y sin `inicio.py`. Actualizar los tests de encabezados y páginas. Verificar con `uv run pytest services/sales/tests/unit`

## 6. payments y notifications

- [x] 6.1 payments: mover el encabezado a `encabezado.py` con `logo_inicio()`, conservar "Mi saldo" y usar `pagina_raiz` en `/`. Actualizar los tests. Verificar con `uv run pytest services/payments/tests/unit`
- [x] 6.2 notifications: mover el encabezado a `encabezado.py` con `logo_inicio()` y usar `pagina_raiz` en `/`. Actualizar los tests. Verificar con `uv run pytest services/notifications/tests/unit`

## 7. platform: compose, documentación y mockup

- [x] 7.1 Agregar `TICKETERA_MENU_MIS_EVENTOS` a `x-menu-usuario` y a `.env.example`. Verificar con `docker compose config --quiet` y que los cinco servicios la reciben
- [x] 7.2 Actualizar el `README.md` (login y logout, promoción de un cliente, reemplazo del paso de los servicios en construcción conservando `GET /api/v1/sesion`, catálogo, menú de usuario y un paso de navegación por rol) y los READMEs de los servicios que describen su `/`. Verificar que ningún paso usa las páginas eliminadas
- [x] 7.3 Actualizar `docs/mockups/platform/menu-usuario.svg` (logo, entradas por rol, "Servicios" sin Ventas) y los mockups de `/cuenta` y de las páginas de sales cuyo header cambia. Verificar que los enlaces de los READMEs de mockups apuntan a archivos existentes
- [x] 7.4 Agregar la entrada del change en `docs/bitacora.md`. Verificar que tiene fecha, nombre, etapa, resumen, decisiones y problemas

## 8. Verificación

- [x] 8.1 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar en el navegador:
  - la `/` de :3001 a :3005 lleva a `http://localhost:3002/events`, sin sesión, con sesión, con una cookie vencida y con identity detenido;
  - el logo de una página de cada servicio lleva a `/events`;
  - ingresando desde `/events`, `admin@ticketera.local` llega a `/admin/usuarios`, `cliente@ticketera.local` a `/mis-entradas` y `owner@ticketera.local` a `/events`; con `TICKETERA_MENU_MIS_EVENTOS=true` el menú del owner muestra "Mis eventos" (la página llega con el change de catalog);
  - ingresando o registrándose desde `/eventos/e-1` de sales se vuelve al evento;
  - `/login` con sesión lleva al inicio, y con `sesion=requerida` muestra el formulario;
  - "Cerrar sesión" del menú y de `/cuenta` llevan a `/events` como visitante;
  - el menú de cada rol y los headers coinciden con las specs, y el menú se usa con el teclado;
  - con sales detenido, `/events` y `/cuenta` se muestran.
- [x] 8.2 Ejecutar `uv run pytest` en `packages/ticketera-ui`, `packages/ticketera-auth` y los cinco servicios, `uv run ruff check`, `uv run ruff format --check`, `openspec validate etapa1-platform-navegacion --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Coordinar con jaque12 (encabezado y páginas del owner en catalog) y con leojm27 (headers de sales) antes de implementar.
- Archivar el change y abrir el PR de `feature/platform/etapa1-platform-navegacion` contra `service/platform`.
- El change que agregue `/owner/events` activa `TICKETERA_MENU_MIS_EVENTOS` en compose.
