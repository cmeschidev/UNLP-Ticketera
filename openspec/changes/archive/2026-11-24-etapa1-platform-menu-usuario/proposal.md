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
- Sin sesión, el desplegable muestra un formulario de login nativo contra identity, con `next` en la
  página actual, y el link "Registrarse".
- Con sesión, el ícono aparece resaltado y el menú muestra, en orden: el email (si el token lo trae),
  las entradas por rol ("Mis entradas", "Mis eventos", "Mi saldo"), la sección "Servicios" para
  `admin` o `<servicio>:admin`, y "Perfil" y "Cerrar sesión".
- El menú resuelve la sesión por su cuenta, también en páginas públicas: valida la cookie con el
  JWKS y, si no hay sesión válida o identity no responde, se muestra como visitante sin redirigir.
- Las URLs de cada interfaz se configuran con `TICKETERA_<SERVICIO>_UI_URL` (con valor por defecto
  `http://localhost:300N`), y las entradas cuyas páginas todavía no existen ("Mis eventos",
  "Dashboard") se habilitan por configuración.
- `ticketera-auth` expone en `Principal` el claim opcional `email` del token.
- Cada servicio con interfaz (identity, catalog, sales, payments, notifications) **conserva su
  header** y reemplaza sus links de sesión por el menú compartido, que va al final del header. Las
  páginas cuyo header no mostraba la sesión (sales: evento, reservas, compra, mis entradas) también
  lo suman.
- Compose pasa las variables de URLs a todos los servicios con interfaz; `.env.example` y README las
  documentan.
- Mockup del menú en sus tres estados en `docs/mockups/platform/`.

**Fuera de este change:** identity todavía no emite el claim `email`. Se agrega en un change propio
de identity (`etapa1-identity-email-en-token`), porque cada change apunta a un solo servicio y la
emisión de tokens es de identity. Mientras tanto, el menú se muestra sin la línea del email.

## Capabilities

### New Capabilities
- `platform/user-menu`: menú de usuario compartido de las interfaces Reflex: estados con y sin
  sesión, entradas por rol y de administración, configuración de URLs, resolución de sesión sin
  redirección, accesibilidad y su incorporación en el header de cada servicio.

### Modified Capabilities
- `platform/service-auth`: el principal autenticado expone además el email del usuario cuando el
  token trae el claim `email` (opcional; los tokens de servicio no lo llevan).

## Impact

- **Código nuevo:** `packages/ticketera-ui/` (Reflex, `ticketera-auth`), con tests unitarios.
- **Código modificado:** `packages/ticketera-auth/` (claim `email` en `Principal`); headers de las
  páginas de identity, catalog, sales, payments y notifications (se quitan sus links y botones de
  sesión propios y se suma el componente); `pyproject.toml` de cada servicio con interfaz
  (dependencia `ticketera-ui`) y `uv.lock`.
- **APIs:** ninguna cambia. El menú usa los endpoints existentes de identity
  (`POST /api/v1/auth/login/form`, `POST /api/v1/auth/logout`, JWKS).
- **Infraestructura:** variables `TICKETERA_<SERVICIO>_UI_URL` y las marcas de páginas disponibles
  en `docker-compose.yml` y `.env.example`. Los Dockerfiles ya copian `packages/`, así que no
  cambian.
- **Otros servicios:** sin cambios de contrato. El dashboard, cuando exista, usa el mismo componente.

## Rollback

- Revertir los commits del change. No hay migraciones ni cambios de API, así que no hace falta
  downgrade de datos.
- Si solo falla el menú en un servicio, ese servicio puede volver a sus links anteriores sin tocar
  el paquete ni los demás servicios.
- El claim `email` en `Principal` es opcional: quitarlo no afecta a los servicios que no lo usan.
