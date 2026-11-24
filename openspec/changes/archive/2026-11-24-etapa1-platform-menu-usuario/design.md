# Design

## Context

Ver `proposal.md` (Why). Estado actual relevante:

- Cada servicio arma su header con `rx.el.header` y la clase `tk-encabezado`: identity con
  `barra(*items)` en sus páginas comunes; catalog, payments, notifications y sales (inicio) con un
  `encabezado()` que pone "Mi cuenta" y un formulario nativo de logout; catalog (listado) alterna
  visitante/sesión con `EventosState.con_sesion`; sales (evento, reservas, compra, mis entradas,
  entrada) usa otro `encabezado()` con el logo y "Mis entradas", sin sesión.
- El login y el logout son formularios HTML nativos a identity (`/api/v1/auth/login/form` y
  `/api/v1/auth/logout`), que setean o borran cookies `HttpOnly`. Reflex no puede leer esas cookies
  desde el navegador; sí las recibe el backend en `router.headers.cookie`.
- `ticketera-auth` ya ofrece `TokenValidator`, `JwksKeyProvider`, `parse_cookie_header`,
  `ACCESS_TOKEN_COOKIE` y `Principal` (`user_id`, `roles`, `jti`, `source`, `kind`). Catalog ya
  valida la cookie sin redirigir en su listado público.
- El token de usuario hoy trae `sub`, `roles`, `iat`, `exp`, `jti`, `iss` y opcionalmente
  `token_use`; no trae `email`. `issue_token` de `ticketera_auth.testing` ya acepta claims extra.
- `AUTH_ALLOWED_ORIGINS` ya incluye `http://localhost:3001` a `:3009`, así que el `next` de
  cualquier página de un servicio es aceptado por identity.
- Reflex 0.11 con Radix: `rx.menu` (dropdown menu) y `rx.popover` disponibles; `rx.icon` con Lucide.
- Los Dockerfiles copian `packages/` completo y el workspace incluye `packages/*`.

## Goals / Non-Goals

**Goals:**
- Un único componente de menú que cada servicio inserta en su header con una línea.
- La regla de "quién ve qué" como función pura, probada sin Reflex.
- Resolver la sesión del menú en el backend de cada servicio, sin redirecciones y sin exponer el token.

**Non-Goals:**
- Un header compartido o un layout común de páginas.
- Login por API (fetch) desde la página o errores de credenciales dentro del desplegable.
- Emitir el claim `email` en identity (change propio de identity).
- Cambiar `resolve_page_session` ni el comportamiento de las páginas protegidas.

## Decisions

### D1. Paquete `ticketera-ui` con tres piezas

`packages/ticketera-ui/` (módulo `ticketera_ui`), dependiente de `reflex` (misma versión fijada que
los servicios) y `ticketera-auth`:

1. **Regla del menú (pura):** `entradas_menu(sesion, config) -> list[Seccion]`, donde `sesion` es un
   valor simple (`con_sesion`, `email`, `roles`) y `config` contiene las URLs de cada interfaz y las
   marcas de páginas disponibles. Devuelve secciones ordenadas (`usuario`, `rol`, `servicios`,
   `cuenta`) con entradas `(etiqueta, href)` o la acción de logout. Sin Reflex ni red.
2. **Configuración:** `MenuConfig.from_env()` lee `TICKETERA_<SERVICIO>_UI_URL` y las marcas
   `TICKETERA_MENU_MIS_EVENTOS` y `TICKETERA_MENU_DASHBOARD` (booleanas, `false` por defecto), y
   reutiliza `AuthConfig` para la URL pública de la API de identity.
3. **Componente y estado:** `menu_usuario() -> rx.Component` y `MenuUsuarioState(rx.State)`.

Alternativa descartada: copiar el componente en cada servicio (es lo que hay hoy y se desalineó).
Alternativa descartada: ponerlo dentro de `ticketera-auth`, que no depende de Reflex y lo usan
también las APIs.

### D2. La sesión del menú se resuelve con `on_mount` del propio componente

El componente dispara `MenuUsuarioState.cargar` en `on_mount`. El handler, en el backend del
servicio, lee `self.router.headers.cookie`, extrae `access_token` y lo valida con un
`TokenValidator` propio del paquete (un `JwksKeyProvider` por proceso, creado de forma perezosa
desde `AuthConfig`). Con `Principal` de usuario guarda `con_sesion=True`, `email` y `roles`; con
cualquier rechazo, token de servicio o excepción de claves, `con_sesion=False`. También guarda
`pagina_actual = self.router.url` para el `next` del login.

Así ningún servicio tiene que agregar nada a sus `on_load`: el menú se carga solo, también en
páginas públicas. El estado del navegador solo recibe `con_sesion`, `email`, `roles` y
`pagina_actual`; el token nunca se asigna a una variable de estado.

Alternativa descartada: que cada página pase la sesión al componente desde su `on_load` (obliga a
tocar cada `on_load`, y las páginas públicas no resuelven sesión).
Alternativa descartada: usar `resolve_page_session` (redirige a refresh/login; el menú no debe
redirigir).

Mientras `cargar` no terminó, el menú se dibuja como visitante (estado inicial), lo que evita
parpadeos de entradas que después desaparecen.

```mermaid
sequenceDiagram
    participant N as Navegador
    participant S as Backend Reflex del servicio
    participant I as identity (JWKS)
    N->>S: abre la página (websocket, on_mount del menú)
    S->>S: lee cookie access_token del handshake
    alt sin claves en memoria o kid nuevo
        S->>I: GET /api/v1/auth/jwks (sync, timeout)
        I-->>S: claves (o timeout → visitante)
    end
    S->>S: valida token → con_sesion, email, roles
    S-->>N: delta de estado (sin token)
    N->>N: dibuja el ícono y el menú
```

### D3. Popover para el login, menú desplegable para la sesión

- Sin sesión: `rx.popover` con el formulario nativo (`rx.el.form`, `method="post"`,
  `on_submit=None`, campos `email`, `password` y `next` oculto con `pagina_actual`). El dropdown
  menu de Radix captura el teclado para la navegación por tipeo, lo que rompe los campos de texto;
  el popover no.
- Con sesión: `rx.menu.root` con `rx.menu.trigger` (el ícono) y `rx.menu.content` con
  `rx.menu.label` (email), `rx.menu.item` con links, `rx.menu.separator` entre secciones y un
  formulario nativo de logout dentro del último ítem.
- Radix resuelve apertura con Enter/Espacio, navegación con flechas/Tab, cierre con Escape o click
  afuera y retorno del foco al disparador. El disparador es un `rx.icon_button` con `aria_label`
  "Cuenta" y el ícono `circle-user`; con sesión usa `var(--tk-color-primario)`, sin sesión
  `var(--tk-color-texto-suave)`.

### D4. Destinos y orden

| Sección | Condición | Entrada | Destino |
|---|---|---|---|
| usuario | email no vacío | "Sesión iniciada como <email>" | (etiqueta, sin link) |
| rol | `customer` | Mis entradas | `<sales>/mis-entradas` |
| rol | `event_owner` y marca | Mis eventos | `<catalog>/owner/events` |
| rol | `event_owner` | Mi saldo | `<payments>/owner/saldo` |
| servicios | `admin` o `identity:admin` | Identity | `<identity>/admin/usuarios` |
| servicios | `admin` o `catalog:admin` | Catálogo | `<catalog>/` |
| servicios | `admin` o `sales:admin` | Ventas | `<sales>/` |
| servicios | `admin` o `payments:admin` | Pagos | `<payments>/simulador` |
| servicios | `admin` o `notifications:admin` | Notificaciones | `<notifications>/envios` |
| servicios | (`admin` o `dashboard:admin`) y marca | Dashboard | `<dashboard>/` |
| cuenta | con sesión | Perfil | `<identity>/cuenta` |
| cuenta | con sesión | Cerrar sesión | `POST <identity-api>/api/v1/auth/logout?next=<identity>/login` |

Las secciones vacías no se dibujan, y tampoco el separador que las precede. Los roles
`<servicio>:admin` todavía no los asigna nadie (los define la spec del dashboard); la regla ya los
contempla para no cambiar el menú cuando aparezcan. La página de administración de pagos es
`/simulador` (gateways, retenciones y liquidaciones); catalog y sales no tienen una todavía, por eso
van a su inicio.

### D5. URLs por variable con número de orden

`TICKETERA_IDENTITY_UI_URL` (:3001), `TICKETERA_CATALOG_UI_URL` (:3002), `TICKETERA_SALES_UI_URL`
(:3003), `TICKETERA_PAYMENTS_UI_URL` (:3004), `TICKETERA_NOTIFICATIONS_UI_URL` (:3005) y
`TICKETERA_DASHBOARD_UI_URL` (:3006, número reservado en la spec del dashboard). Compose las define
una vez con un ancla YAML y las pasa a los cinco servicios con interfaz, armadas desde los
`*_UI_PORT` existentes. La URL de identity del menú es la misma que `AUTH_IDENTITY_UI_URL`; si una
está y la otra no, se usa la de `ticketera-ui`, con la de auth como valor por defecto.

Alternativa descartada: reutilizar las variables propias de cada servicio (`SALES_UI_URL`,
`CATALOG_UI_URL`): cada servicio solo define algunas y con nombres distintos.

### D6. `email` opcional en `Principal`

`Principal` gana `email: str = ""`. `TokenValidator` lo llena con el claim `email` si es un string
no vacío y lo deja vacío en cualquier otro caso, sin rechazar el token. Los servicios que no lo usan
no cambian. Es aditivo y compatible con tokens ya emitidos.

### D7. Incorporación en cada servicio

- identity: `barra()` deja de recibir los items de sesión y agrega `menu_usuario()` al final; las
  páginas de login y registro también lo muestran (como visitante, sin sesión).
- catalog: `encabezado()` del inicio y del listado reemplazan "Mi cuenta"/logout y
  `encabezado_visitante`/`encabezado_sesion` por el menú; `EventosState.con_sesion` se elimina si
  ya no tiene otro uso.
- sales: los dos `encabezado()` conservan el logo y "Mis entradas" y suman el menú.
- payments y notifications: `encabezado()` reemplaza "Mi cuenta"/logout por el menú. La página del
  gateway simulado y el checkout conservan el header que tengan, con el menú agregado.
- Cada servicio suma `ticketera-ui` a sus dependencias (`uv add --package <svc> ticketera-ui`).

### Microservicios, contratos, roles y datos

- **Afectados:** platform (`ticketera-ui`, `ticketera-auth`, compose) y la capa de presentación de
  identity, catalog, sales, payments y notifications. Ningún agregado ni evento de dominio cambia.
- **Contratos:** ninguno nuevo. Interacciones existentes con identity: login y logout por
  formulario nativo desde el navegador; JWKS desde el backend de cada servicio (sync, con el
  timeout, caché y circuito ya definidos en `platform/service-auth`). Si identity no responde, el
  menú queda como visitante y el resto de la página funciona; el login desde el menú fallará como
  falla hoy desde la página de login.
- **Roles:** no hay endpoints nuevos. El menú muestra entradas según `customer`, `event_owner`,
  `admin` y `<servicio>:admin`; la autorización real sigue en cada página de destino.
- **Caché:** solo la de claves públicas que ya hace `JwksKeyProvider` (en proceso, TTL y refresco
  configurados por `AUTH_*`). La sesión no se cachea: se valida en cada montaje del menú.
- **Concurrencia e idempotencia:** no hay agregados modificables. Un envío repetido del login lo
  resuelve identity (cada login crea su sesión; la última cookie queda vigente).
- **docker-compose:** sin contenedores, puertos ni healthchecks nuevos; solo variables de entorno
  en los servicios con interfaz. Los datos demo no cambian.

## Risks / Trade-offs

- [El handshake del websocket no trae la cookie en algún navegador o proxy] → `router.headers.cookie`
  ya lo usan catalog y todas las páginas protegidas; si faltara, el menú queda como visitante.
- [Cada servicio vuelve a validar el token en cada página] → validación local con claves en memoria,
  sin red salvo refresco del JWKS.
- [Parpadeo: el ícono aparece neutro y se resalta al cargar] → aceptable; se evita mostrar entradas
  de más.
- [Dos fuentes de URL de identity (`AUTH_IDENTITY_UI_URL` y `TICKETERA_IDENTITY_UI_URL`)] → la de
  `ticketera-ui` toma por defecto la de auth y compose define ambas desde el mismo puerto.
- [Las entradas de "Servicios" llevan a páginas que el usuario con `<servicio>:admin` quizás no
  pueda abrir hasta que existan sus permisos] → la página de destino sigue autorizando; se resuelve
  con el change del dashboard que crea esos roles.
- [Sin el claim `email` hasta el change de identity] → la línea del email se omite; el resto del
  menú funciona.

## Migration Plan

1. Agregar `email` opcional a `Principal` y su lectura en `TokenValidator`, con tests.
2. Crear `ticketera-ui` (regla, configuración, estado y componente) con sus tests.
3. Incorporar el menú servicio por servicio, ajustando sus tests de header.
4. Variables en compose, `.env.example` y README; mockup.
5. Verificar desde una copia limpia con Docker.

Rollback: revertir los commits; sin migraciones ni cambios de API. Un servicio puede volver a sus
links anteriores sin afectar a los demás.
