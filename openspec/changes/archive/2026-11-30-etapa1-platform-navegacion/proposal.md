# Proposal

## Why

tiketeAR se reparte en cinco interfaces sin una entrada única: la `/` de cada servicio es una página de
prueba o exige sesión, el logo solo a veces es un link y todo login sin destino termina en "Mi cuenta".
Además, el ícono de login devuelve siempre a la página actual, así que nadie llega a la página donde
trabaja. Conviene resolverlo antes de cerrar la Etapa I, cuando existen las páginas a las que hay que
llegar. Surge de `.scratch/navegacion/spec.md`.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre "autenticación" y las interfaces de los tres
tipos de usuario (administradores, event owners y clientes).

## What Changes

- **Entrada única:** `/events` de catalog. El logo de todos los headers lleva ahí, la `/` de los cinco
  servicios redirige ahí sin pedir sesión y el cierre de sesión termina ahí. Se quitan las páginas de
  prueba de catalog, sales, payments y notifications.
- **URL de inicio por rol**, con una sola regla en `ticketera-ui`: `admin` → administración de usuarios;
  `identity:admin` → la misma página; `event_owner` → `/owner/events` de
  catalog; `customer` → `/mis-entradas` de sales; si no, `/events`.
- **Marca `TICKETERA_MENU_MIS_EVENTOS`**, apagada por defecto, porque `/owner/events` todavía no existe.
  Apagada, el `event_owner` va a `/events`.
- **BREAKING (comportamiento):** el login, la renovación y `next` no permitido terminan en la URL de
  inicio, no en `/cuenta`. Un `next` permitido se sigue respetando.
- **Ícono de login:** no manda `next` desde `/events` de catalog ni desde la `/` de un servicio.
- **`/login` con sesión vigente** redirige al `next` permitido o a la URL de inicio, sin bucles con una
  página que no acepta esa sesión. El registro conserva `next`.
- **Menú:** suma "Mis eventos" y "Mis entradas" según el rol. En "Servicios", Catálogo lleva a `/events`
  y Ventas se oculta hasta tener una página de administración. Pagos y Notificaciones las ve solo
  `admin`, porque sus páginas no aceptan a `payments:admin` ni a `notifications:admin`.
- **Headers:** salen "Inicio", "Configuración" y "Mis entradas"; siguen "Mis reservas" y "Mi saldo".
- **`/cuenta`:** link a "Mis entradas" para quien tiene `customer` junto con `admin` o `event_owner`.

**Fuera de este change:** la restricción de compra (`etapa1-sales-restriccion-compra`), la página
`/owner/events` (`etapa1-catalog-gestion-eventos`), los dashboards y un header compartido.

## Capabilities

### New Capabilities
- `platform/navigation`: entrada única, logo, raíz de cada servicio y URL de inicio según los roles.

### Modified Capabilities
- `platform/user-menu`: `next` del ícono de login, entradas "Mis eventos" y "Mis entradas", destinos de
  "Servicios" y destino del cierre de sesión.
- `platform/service-auth`: el login exigido por una página que no aceptó la sesión se marca como tal.
- `identity/sessions`: destinos del login, la renovación y el logout, y página de login con sesión.
- `identity/user-accounts`: `next` conservado en el registro y link a las entradas en la cuenta.
- `catalog/event-catalog`: links del encabezado de `/events`.
- `catalog/service-base`, `sales/service-base`, `payments/service-base`, `notifications/service-base`:
  se quita la página inicial con sesión.

## Impact

- **Código:** `packages/ticketera-ui` (regla, logo, raíz, menú), `packages/ticketera-auth` (URL de
  login), identity (API de sesiones, login, registro, cuenta, raíz) y los headers y raíces de catalog,
  sales, payments y notifications. Sin cambios de base ni migraciones.
- **Contrato:** `GET /api/v1/auth/refresh`, `POST /api/v1/auth/login/form` y `POST /api/v1/auth/logout`
  conservan método, parámetros y códigos; cambia el destino por defecto de la redirección.
- **Configuración:** variable nueva `TICKETERA_MENU_MIS_EVENTOS` en compose y `.env.example`.
- **Documentación:** README, READMEs de `ticketera-ui` y de los servicios, mockup del menú.
- **Coordinación:** toca el encabezado y la página inicial de catalog (jaque12) y los headers de sales
  (leojm27). No depende de `etapa1-sales-restriccion-compra`.
- **Base:** la implementación parte de una rama con `dev` al día: `service/platform` todavía no tiene las
  solicitudes de roles de identity (#87), cuyas páginas usan el mismo header.

## Rollback

Revertir el merge del change y reconstruir las imágenes. No hay datos ni migraciones; las cookies y las
sesiones abiertas siguen sirviendo. Si solo falla "Mis eventos", alcanza con apagar
`TICKETERA_MENU_MIS_EVENTOS` y reiniciar los servicios con interfaz.
