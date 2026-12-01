# Design

## Context

Ver `proposal.md` (Why). Lo que condiciona el diseño:

- `ticketera-ui` ya tiene la regla pura del menú (`entradas_menu`), la configuración de URLs
  (`MenuConfig`) y el estado que resuelve la sesión (`MenuUsuarioState.cargar`, en `on_mount`). Los cinco
  servicios con interfaz dependen de él, también identity.
- El frontend de cada servicio se **compila al construir la imagen** (`reflex export`), donde no están
  las `TICKETERA_*_UI_URL` de compose. Una URL escrita en un componente queda fija; una que viene del
  estado se resuelve en ejecución. Hoy los headers de catalog y sales arman sus URLs al compilar.
- identity emite la sesión en `SesionEmitida` (`usuario_id`, `access`, `refresh`), sin los roles. El
  destino por defecto es `cuenta_url` en `presentation/api/web.py`.
- `resolve_page_session` manda primero a renovar y, si la página vuelve con `auth_refreshed=1` y sigue
  sin sesión, al login.

## Goals / Non-Goals

**Goals:** una sola regla de destino por rol, usada por identity y coherente con el menú; URLs en tiempo
de ejecución; ningún ciclo de redirecciones entre `/login` y una página.

**Non-Goals:** extraer el header completo a `ticketera-ui`; cambiar los atributos de las cookies o el
flujo de renovación; tocar las páginas de administración; la restricción de compra.

## Microservicios y contextos

Afecta la presentación de identity, catalog, sales, payments y notifications, y los paquetes
`ticketera-ui` y `ticketera-auth`. El único cambio fuera de la presentación es que `SesionEmitida` suma
los roles. No hay agregados, eventos de dominio, tablas ni cachés nuevos o modificados, y no se suman
llamadas entre servicios. Se elimina una: catalog deja de consultar `GET /api/v1/tickets` de sales para
su header; sigue consultando `GET /api/v1/reservations/mine` (sincrónica, 3 s, falla en silencio sin
"Mis reservas").

## Decisions

### D1. Regla única en `ticketera-ui`: `url_inicio(roles, config)`

Función pura junto a `entradas_menu`, que comparte con ella la tabla de páginas de administración:

| Servicio | Etiqueta | Ruta | Roles que la ven en "Servicios" | URL de inicio para |
|---|---|---|---|---|
| identity | Identity | `/admin/usuarios` | `admin`, `identity:admin` | `admin`, `identity:admin` |
| catalog | Catálogo | `/events` | `admin`, `catalog:admin` | nadie |
| payments | Pagos | `/simulador` | `admin` | nadie |
| notifications | Notificaciones | `/envios` | `admin` | nadie |
| dashboard | Dashboard | `/` | `admin`, `dashboard:admin`, con su marca | nadie |

`/simulador` y `/envios` exigen `admin` y siguen así: abrirlas a `payments:admin` o `notifications:admin`
les daría operaciones de dinero y de envíos. Hoy el menú los manda ahí y terminan en "No tenés acceso".
Cuando existan páginas que acepten esos roles (los mini dashboards), se cambia la fila.

`sales` no tiene fila hasta que exista su página de administración. Agregarla es una línea. `url_entrada(config)` devuelve `<catalog>/events`.

`MenuConfig` suma `mis_eventos_disponible` (`TICKETERA_MENU_MIS_EVENTOS`), con la misma validación que
`TICKETERA_MENU_DASHBOARD`. Si un `event_owner` tiene la marca apagada, `url_inicio` devuelve la entrada
sin evaluar `customer`.

*Alternativa:* URLs de destino configurables en identity, como decía la spec de dashboards. Se descarta:
duplica en otra configuración lo que el menú ya sabe y permite que se contradigan.

### D2. identity usa la regla; los casos de uso no conocen URLs

`SesionEmitida` suma `roles: frozenset[str]`, que `IniciarSesion` y `RenovarSesion` ya tienen a mano. La
API calcula `next_permitido(next) or url_inicio(sesion.roles, c.menu_config)`. El contenedor expone
`menu_config` (`MenuConfig.from_env(auth=auth_config)`), reemplazable en los tests.

La URL de inicio sale de la configuración propia, así que no pasa por la lista de orígenes permitidos;
`next` sí, siempre. `GET /refresh` sin sesión válida ya no tiene un destino por defecto: manda al login
solo con el `next` permitido.

*Alternativa:* un endpoint `GET /api/v1/auth/inicio` que redirige. Se descarta: agrega un salto y un
contrato nuevo, y el menú no lo necesita.

### D3. `/login` con sesión, sin bucles: `sesion=requerida`

`/login` valida la cookie en su `on_load` con el validador de identity, que tiene sus propias claves. Si
es una sesión de usuario, redirige con `rx.redirect` a `next_permitido(next) or url_inicio(roles)`. El
riesgo es que otra página rechace ese mismo token, por ejemplo por claves viejas o relojes corridos:

```mermaid
sequenceDiagram
    participant N as Navegador
    participant P as Página (sales)
    participant I as identity
    N->>P: GET /mis-reservas (token que sales rechaza)
    P-->>N: redirige a /auth/refresh?next=P
    N->>I: GET /auth/refresh
    alt refresh válido
        I-->>N: 302 P?auth_refreshed=1 (cookies nuevas)
        N->>P: GET P?auth_refreshed=1 (la sigue rechazando)
        P-->>N: redirige a /login?next=P&sesion=requerida
    else sin refresh
        I-->>N: 302 /login?next=P&sesion=requerida
    end
    N->>I: /login?next=P&sesion=requerida
    Note over I: no redirige aunque el token sea vigente:<br/>muestra el formulario
```

Quien agrega la marca es quien sabe que la sesión no sirvió: `resolve_page_session` y la renovación
fallida. `/login` tampoco redirige con `error` (para que se vea el mensaje) ni con `registrado`. La marca
solo evita la redirección automática: no autoriza nada, y sacarla a mano a lo sumo repite una vuelta.

*Alternativas:* no redirigir nunca con `next`, que contradice lo decidido; contar redirecciones en una
cookie, que suma estado para lo mismo.

### D4. Logo y raíz compartidos, con URL en tiempo de ejecución

- `logo_inicio()` en `ticketera-ui`: link con la imagen actual (`/shared/brand/logo.svg`, clase
  `tk-logo`), `aria_label` "tiketeAR, ir al catálogo de eventos" y `href=MenuUsuarioState.entrada_url`.
  El valor por defecto de la Var es el de la configuración al compilar y `cargar` lo actualiza. Todo
  header con logo tiene `menu_usuario()`, que es quien dispara `cargar`.
- `pagina_raiz()` y `RaizState.on_load` en `ticketera-ui`: redirige con `rx.redirect(url_entrada(...))`,
  sin mirar la cookie, y dibuja un spinner con el link "Ir al catálogo de eventos" como respaldo. Cada
  servicio la registra en `/`. Se eliminan `InicioState` y `contenido()` de catalog, sales, payments y
  notifications. Los encabezados de payments y notifications, que vivían en `inicio.py` y usan otras
  páginas, pasan a un módulo `encabezado.py`.
- Las entradas "Mis eventos" y "Mis entradas" ya viajan en `items`, calculados en ejecución.
- El botón "Cerrar sesión" de `/cuenta` usa `MenuUsuarioState.logout_action` en lugar de una URL fijada
  al compilar.

*Alternativa:* redirigir `/` con un servidor delante (nginx). Se descarta: el frontend lo sirve Reflex y
no hay proxy en el compose.

### D5. Cuándo el ícono omite `next`

`url_login(config, pagina)` lo omite si la página, sin query ni barra final, es `<catalog>/events` o la
URL base de alguna interfaz configurada. Se compara con las URLs de la configuración y no por la ruta
suelta, para que `/events` de otro servicio no cuente. En login y registro conserva el `next` que ya
traían.

### D6. Headers

- catalog: logo, "Mis reservas" (como hoy) y menú. Se quitan "Inicio", "Configuración", "Mis entradas" y
  la consulta de entradas a sales.
- sales: logo, "Mis reservas" y menú. `encabezado()` pierde `tiene_entradas` y `siguiente`, que ya no se
  usan, y las páginas dejan de consultar las entradas solo para el header. La redirección a `/` del
  checkout con un usuario inválido pasa a terminar en `/events`, sin cambios de código.
- payments, notifications e identity: cambia solo el logo. `/cuenta` conserva "Administrar usuarios" y
  suma el link a las entradas.

## Contratos

| Endpoint | Entrada | Respuesta | Errores | Roles |
|---|---|---|---|---|
| `POST /api/v1/auth/login/form` | formulario `email`, `password`, `next` opcional | 303 a `next` permitido o a la URL de inicio, con cookies; 303 a `/login?error=...` si falla | 403 (Origin) | público |
| `GET /api/v1/auth/refresh` | `next` opcional, cookie `refresh_token` | 302 a `next` permitido o a la URL de inicio, con `auth_refreshed=1`; 302 a `/login?...&sesion=requerida` sin sesión | ninguno | público |
| `POST /api/v1/auth/logout` | `next` opcional | 204 sin `next`; 303 a `next` permitido o a la entrada | 403 (Origin) | público |

Métodos, parámetros y códigos no cambian. `POST /api/v1/auth/login` y `POST /api/v1/auth/refresh` (JSON)
no cambian. Se actualizan las descripciones de OpenAPI.

**Páginas:** `/` y `/login` son públicas; `/cuenta` exige sesión; las demás conservan sus roles.

**Concurrencia e idempotencia:** no se modifica ningún agregado. El login repetido crea otra sesión, como
hoy; la renovación conserva su bloqueo y su período de gracia; el logout ya es idempotente.

**Fallas:** la raíz, el logo y la URL de inicio no dependen de ningún servicio. Si el destino está caído,
el navegador muestra su error; no se cambia el destino.

**Caché:** no se agrega ninguna.

## Compose

Sin contenedores, puertos ni healthchecks nuevos (los actuales usan `/health/ready` de la API, no la `/`
de la interfaz). `x-menu-usuario` suma
`TICKETERA_MENU_MIS_EVENTOS: ${TICKETERA_MENU_MIS_EVENTOS:-false}`. Los datos demo no cambian: los tres
usuarios cubren los tres destinos.

## Risks / Trade-offs

- [Con una cookie vencida, el middleware puede rechazar el estado de Reflex antes de hidratar (riesgo
  ya documentado en el README de catalog), y la raíz no redirige] → el link de respaldo queda en el HTML
  compilado; se verifica con una cookie vencida en la tarea 8.1.
- [`sesion=requerida` cambia la URL exacta que esperan tests de los servicios que usan
  `resolve_page_session`] → se ajustan en el mismo change; los servicios no arman esa URL por su cuenta.
- [Choques con las páginas del owner de catalog y los headers de sales] → coordinar el orden con jaque12
  y leojm27, y mergear `dev` en la rama antes del PR.
- [`sales:admin`, `payments:admin` y `notifications:admin` dejan de ver "Servicios"] → aceptado en la
  spec hasta que tengan una página que los acepte; las entradas que pierden no les servían.
- [Un `admin` con la sesión vieja no ve el cambio de roles hasta renovar] → igual que hoy.

## Migration Plan

1. Mergear y reconstruir las imágenes de los cinco servicios: los paquetes compartidos van en la misma
   versión del monorepo.
2. Al mergear la página del owner, su change activa `TICKETERA_MENU_MIS_EVENTOS` en compose.
3. Rollback: ver `proposal.md`.

Durante un despliegue parcial, un servicio viejo manda al login sin `sesion=requerida`: el ciclo solo
aparecería si además rechaza un token que identity acepta.
