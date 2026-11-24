# Proposal

## Why

Cada interfaz maneja la sesión en su header con links de texto ("Mi cuenta", "Cerrar sesión",
"Ingresar", "Registrarse") copiados en cada servicio, que ya se desalinearon: la página de un evento
en sales no muestra la sesión y catalog sí. Para iniciar sesión hay que ir al login de identity y
volver, y un administrador no tiene desde el header cómo llegar a la administración de cada
microservicio sin conocer puertos y rutas. Conviene resolverlo ahora, antes de cerrar la Etapa I,
porque mejora los mockups y las interfaces que se entregan y evita que cada servicio nuevo (el
dashboard) vuelva a copiar el mismo código. Surge de `.scratch/menu-usuario/spec.md`.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre "autenticación" y "mockups" en las interfaces
de los tres tipos de usuario (administradores, event owners y clientes).

## What Changes

- Paquete nuevo del workspace `ticketera-ui` (`packages/ticketera-ui/`) que expone **solo el menú de
  usuario**: un ícono de persona con su desplegable, la regla que decide qué entradas ve cada persona
  y el estado de sesión que usa. No incluye header, logo ni otros links.
- Sin sesión, el ícono lleva a la página de login de identity con `next` en la página actual. La
  primera versión desplegaba un formulario en un popover; se quitó porque confundía.
- Con sesión, el ícono aparece resaltado y el menú muestra, en orden:
  la sección "Servicios" para
  `admin` o `<servicio>:admin`, y "Perfil" y "Cerrar sesión".
- El menú resuelve la sesión por su cuenta, también en páginas públicas: valida la cookie con el
  JWKS y, si no hay sesión válida o identity no responde, se muestra como visitante sin redirigir.
- Las URLs de cada interfaz se configuran con `TICKETERA_<SERVICIO>_UI_URL` (con valor por defecto
  `http://localhost:300N`), y la entrada
  "Dashboard", cuya página todavía no existe, se habilita por configuración.
- payments suma "Mi saldo" a su header, para el `event_owner`.
- Cada servicio con interfaz (identity, catalog, sales, payments, notifications) **conserva su
  header** y reemplaza sus links de sesión por el menú compartido, que va al final del header. Las
  páginas cuyo header no mostraba la sesión (sales: evento, reservas, compra, mis entradas) también
  lo suman.
- Compose pasa las variables de URLs a todos los servicios con interfaz; `.env.example` y README las
  documentan.
- Mockup del menú en sus tres estados en `docs/mockups/platform/`.

**Fuera de este change:** mostrar el email del usuario en el menú. La primera versión lo preveía, con
un claim `email` en el token, y se quitó al probarla.

## Capabilities

### New Capabilities
- `platform/user-menu`: menú de usuario compartido de las interfaces Reflex: estados con y sin
  sesión, entradas de administración, configuración de URLs, resolución de sesión sin
  redirección, accesibilidad y su incorporación en el header de cada servicio.

### Modified Capabilities
- `catalog/event-catalog`: el encabezado de `/events` termina con el menú compartido en lugar de sus
  links de sesión.
- `payments/ledger`: el header de payments da acceso a "Mi saldo".

## Impact

- **Código nuevo:** `packages/ticketera-ui/` (Reflex, `ticketera-auth`), con tests unitarios.
- **Código modificado:** headers de las
  páginas de identity, catalog, sales, payments y notifications (se quitan sus links y botones de
  sesión propios y se suma el componente); `pyproject.toml` de cada servicio con interfaz
  (dependencia `ticketera-ui`) y `uv.lock`.
- **APIs:** ninguna cambia. El menú usa los endpoints existentes de identity
  (la página de login, `POST /api/v1/auth/logout` y el JWKS).
- **Infraestructura:** variables `TICKETERA_<SERVICIO>_UI_URL` y las marcas de páginas disponibles
  en `docker-compose.yml` y `.env.example`. Los Dockerfiles ya copian `packages/`, así que no
  cambian.
- **Otros servicios:** sin cambios de contrato. El dashboard, cuando exista, usa el mismo componente.

## Rollback

- Revertir los commits del change. No hay migraciones ni cambios de API, así que no hace falta
  downgrade de datos.
- Si solo falla el menú en un servicio, ese servicio puede volver a sus links anteriores sin tocar
  el paquete ni los demás servicios.
