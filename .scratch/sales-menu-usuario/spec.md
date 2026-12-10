# Spec: header de sales con el formato del menú de usuario

Status: done

Etapa I (mejora de la interfaz de sales). Dos changes sugeridos, cada uno en su
`feature/sales/<change>` que sale de `service/sales`: `etapa1-sales-header-limpieza` (issue 01, ya) y
`etapa1-sales-menu-usuario` (issue 02, cuando platform tenga lo suyo en `dev`).

Parte de la spec de navegación de platform (`.scratch/navegacion/spec.md` en `service/platform`) y
del change `etapa1-platform-navegacion`, decisión D6 y tarea 5.2. Esta spec toma la parte de sales de
ese change para que la implemente el equipo de sales.

## Problem Statement

El header de sales no sigue el formato que acordó el equipo para todos los servicios con el menú de
usuario compartido (`ticketera-ui`):

- Tiene un link "Inicio" que repite lo que hace el logo: los dos llevan a `/events` de catalog.
- "Mis entradas" aparece solo si el cliente ya tiene entradas, así que el link aparece y desaparece.
  Para saberlo, cada página consulta las entradas del usuario solo para dibujar el header.
- El logo arma su URL al compilar la interfaz (`reflex export`, al construir la imagen), donde no
  está la configuración de compose. Si cambia `CATALOG_UI_URL`, el logo sigue apuntando al valor viejo.
- `encabezado()` recibe un parámetro `siguiente` que ya no usa (`del siguiente`), y las seis páginas
  lo siguen calculando.
- La `/` de sales es una página de prueba ("Servicio en construcción: por ahora solo muestra la
  sesión") con un header propio cuyo logo no es un link.

## Solution

El header de sales queda como el del resto de los servicios:

```
[logo -> /events]                         Mis reservas*   [menú de usuario]
                                          * solo customer con reservas pendientes
```

- Logo compartido de `ticketera-ui` (`logo_inicio()`), con la URL de la entrada única resuelta en
  ejecución.
- "Mis reservas", como hoy: solo para `customer` con reservas pendientes o en proceso de pago.
- El menú de usuario compartido (`menu_usuario()`) al final. "Mis entradas" pasa a ser una entrada
  del menú para quien tiene `customer`, que la agrega platform en `ticketera-ui`.
- La `/` de sales redirige a `/events` de catalog con `pagina_raiz()` de `ticketera-ui`, sin pedir
  sesión, y se elimina `inicio.py`.

## User Stories

1. Como visitante en la página de un evento, quiero que el logo me lleve al catálogo, para volver a buscar otro evento.
2. Como cliente, quiero ver "Mis reservas" en el header mientras tengo una reserva pendiente, para retomar el pago.
3. Como cliente, quiero llegar a "Mis entradas" siempre desde el mismo lugar (el menú de usuario), aunque todavía no tenga entradas, para no buscar un link que aparece y desaparece.
4. Como usuario de cualquier rol, quiero que el header de sales se vea igual que el de catalog, payments, identity y notifications, para no tener que aprender otra navegación.
5. Como visitante que abre `http://localhost:3003/`, quiero llegar al catálogo de eventos, para no caer en una página de prueba.
6. Como integrante del equipo, quiero que el logo tome la URL de la configuración en ejecución, para que funcione en otro puerto o dominio sin reconstruir la imagen.
7. Como integrante del equipo, quiero que las páginas de sales no consulten las entradas solo para el header, para que cada página haga menos trabajo y falle en menos lugares.

## Implementation Decisions

- **Solo presentación de sales.** No cambian el dominio, los casos de uso, la API, la base ni las
  migraciones. No se suman ni se quitan llamadas a otros servicios.
- **`encabezado(con_sesion, roles, reservas_pendientes)`** en `presentation/pages/evento.py`: pierde
  `tiene_entradas` y `siguiente`. Lo usan seis páginas: evento, reserva, compra, entrada,
  mis_entradas y mis_reservas. Sus States pierden los campos `tiene_entradas` y `siguiente`.
- **`_cargar_sesion_header`** deja de consultar `consultar_tickets()`. Sigue cargando la sesión y las
  reservas pendientes, y sigue fallando en silencio.
- **`/compra/[id]` y `/mis-entradas`** dejan de escribir `tiene_entradas`: solo lo usaban para el header.
- **Sin "Inicio"**: el logo ya lleva a `/events`.
- **Logo y raíz de `ticketera-ui`**: sales no arma su propio logo ni su propia redirección. Si
  `ticketera-ui` todavía no los tiene, la parte que los usa espera (ver issue 02).
- **El menú no se toca desde sales**: las entradas del menú, incluida "Mis entradas", son de
  `ticketera-ui` (platform).
- **Mockups**: `docs/mockups/sales/` se actualiza con el header nuevo (sin "Inicio" ni "Mis entradas"
  en el header).

## Testing Decisions

- **Qué es un buen test:** lo que ve cada persona en el header y adónde la llevan los links, no la
  estructura interna de los componentes.
- **Header (`tests/unit/test_encabezados.py`):** visitante (logo y menú, sin "Mis reservas");
  customer con reservas pendientes (logo, "Mis reservas" y menú, en ese orden); customer sin
  reservas; `event_owner` y `admin` sin "Mis reservas"; "Inicio" y "Mis entradas" no aparecen en el
  header en ningún caso; el menú es el último elemento.
- **Páginas (`tests/unit/test_pages.py` y los de cada página):** las seis compilan con el header
  nuevo; `_cargar_sesion_header` no llama a `consultar_tickets()` (con un doble que falla si se lo
  llama) y sigue en silencio si la sesión o las reservas fallan.
- **Raíz:** `/` de sales usa `pagina_raiz()`; el test de `inicio.py` se reemplaza.
- **Verificación con Docker:** en `http://localhost:3003/eventos/<id>` como visitante, cliente con y
  sin reservas, owner y admin: el header coincide con esta spec; el logo lleva a `/events`; la `/` de
  sales lleva a `/events`.

## Out of Scope

- El menú de usuario y sus entradas ("Mis entradas", "Servicios"): `ticketera-ui`, de platform.
- Los destinos del login y el logout: identity, en `etapa1-platform-navegacion`.
- Los headers de catalog, identity, payments y notifications.
- Un header completo compartido entre servicios.
- La restricción de compra por rol (`etapa1-sales-restriccion-compra`).

## Further Notes

- **Coordinación con platform:** antes del `/opsx:propose`, acordar con quien lleva
  `etapa1-platform-navegacion` que la tarea 5.2 y el delta `specs/sales/service-base` salen de ese
  change y pasan a este. Si no, al archivar habría dos changes con el mismo requisito REMOVED
  ("Página inicial con sesión").
- **Dependencia:** el issue 02 necesita en `dev` `logo_inicio()`, `pagina_raiz()` y la entrada "Mis
  entradas" del menú (tareas 1 y 2 de `etapa1-platform-navegacion`). Hasta entonces, sales quita
  "Mis entradas" del header antes de que exista en el menú y el cliente se queda sin ese link.
- Issues: [`01`](issues/01-limpieza-del-header.md) (se puede hacer ya) y
  [`02`](issues/02-logo-raiz-y-mis-entradas.md) (espera a platform).

## Comments

- 2026-12-03: estado `done`; sus dos issues, la limpieza del header (`etapa1-sales-header-limpieza`) y el logo y "Mis entradas", están hechos.
