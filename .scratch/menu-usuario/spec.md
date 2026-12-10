# Spec: menú de usuario en el header

Status: done

Etapa I (mejora transversal de la interfaz). Surge de una entrevista con `/grill-me` del
2026-11-23. Change: `etapa1-platform-menu-usuario`, archivado el 2026-11-24.

**Modificada por `.scratch/navegacion/spec.md` (2026-11-25):** el menú suma "Mis eventos" y "Mis
entradas"; el ícono de login no manda `next` desde `/events` ni desde las raíces; el cierre de sesión
lleva a `/events`; en "Servicios", Catálogo lleva a `/events` y Ventas se oculta; y el logo pasa a ser
un componente de `ticketera-ui`. Donde difieran, vale la de navegación.

## Problem Statement

En el header de cada interfaz, la sesión se maneja con un link de texto "Mi cuenta" y un botón
"Cerrar sesión", o con "Ingresar" y "Registrarse" si no hay sesión, y cada servicio lo resuelve a su
manera: sales no muestra la sesión en la página de un evento y catalog sí. Para iniciar sesión hay que
ir a la página de login de identity y volver. Un administrador no tiene desde el header ninguna forma
de llegar a las páginas de administración de cada microservicio: tiene que conocer los puertos y las
rutas. Además esa parte del header está copiada en cada servicio, así que cualquier cambio hay que
hacerlo cinco veces y se desalinea.

## Solution

Cada servicio sigue armando su propio header con su logo, sus links y lo que necesite (por ejemplo,
"Mis entradas" en sales o el buscador en catalog), y en el extremo derecho pone un mismo **menú de
usuario** compartido: un ícono de persona. Sin sesión, el ícono lleva a la página de
login de identity; al ingresar, la persona vuelve a la página donde estaba. Con sesión, el ícono aparece resaltado y despliega un menú con una sección
"Servicios" con una entrada por microservicio para quien administra, y al final "Perfil" y "Cerrar
sesión". El menú vive en un paquete compartido del workspace, así que se escribe una vez y se ve
igual en todos los servicios.

## User Stories

1. Como visitante, quiero ver un ícono de persona en el header, para saber dónde iniciar sesión sin buscar un link de texto.
2. Como visitante, quiero que al hacer click en el ícono se abra la página de login, para ingresar en una pantalla clara y dedicada a eso.
3. Como visitante, quiero volver a la misma página después de ingresar desde el menú, para seguir lo que estaba haciendo (por ejemplo, la compra de un evento).
4. Como visitante, quiero llegar al registro desde la página de login, para crear una cuenta si todavía no tengo.
5. Como visitante, quiero ver el error en la página de login de identity si me equivoco de contraseña, para corregirlo y reintentar.
6. Como usuario con sesión, quiero que el ícono se vea resaltado, para darme cuenta de un vistazo de que estoy conectado.
7. Como event owner, quiero un link "Mi saldo" en el header de payments, para ver lo que me deben las ventas.
8. Como usuario con sesión, quiero una entrada "Perfil", para ver y editar mi cuenta en identity.
9. Como usuario con sesión, quiero una entrada "Cerrar sesión", para salir de la plataforma desde cualquier servicio.
10. Como cliente, quiero que el menú tenga solo mi perfil y el cierre de sesión, para no confundirlo con la navegación del servicio.
11. Como event owner, quiero que el menú tenga solo mi perfil y el cierre de sesión, por la misma razón.
12. Como cliente o event owner, quiero que los links propios de mi rol estén en el header o las páginas de cada servicio, para encontrarlos donde se usan.
13. Como administrador, quiero una sección "Servicios" en el menú con una entrada por microservicio, para llegar a la administración de cada uno sin conocer sus puertos ni rutas.
14. Como administrador, quiero que la entrada de identity me lleve a la administración de usuarios, para gestionar cuentas y roles.
15. Como administrador, quiero que la entrada de pagos me lleve a las liquidaciones, para operar los pagos a los owners.
16. Como administrador, quiero que la entrada de notificaciones me lleve a sus envíos, para revisar qué se mandó.
17. Como administrador, quiero entradas a catálogo y ventas, para llegar también a esos servicios.
18. Como administrador, quiero una entrada al dashboard cuando exista, para llegar al tablero central.
19. Como administrador de un solo servicio (`<servicio>:admin`), quiero ver solo la entrada de mi servicio en "Servicios", para no ver opciones que no puedo usar.
20. Como administrador que además es cliente u owner, quiero que el menú no sume entradas por esos roles, para que tenga solo "Servicios", mi perfil y el cierre de sesión.
21. Como usuario, quiero ver el menú con mi sesión también en las páginas públicas (el catálogo, la página de un evento), para saber si estoy conectado antes de comprar.
22. Como usuario de teclado o lector de pantalla, quiero abrir el menú con el teclado, recorrer sus entradas y cerrarlo con Escape, y que el ícono tenga un nombre accesible, para usar el menú sin mouse.
23. Como usuario, quiero que el menú se cierre al hacer click afuera, para que no tape la página.
24. Como usuario en el celular, quiero que el menú siga entrando en el header en pantallas chicas, para usarlo igual que en la computadora.
25. Como usuario, quiero no ver entradas que llevan a páginas que todavía no existen, para no caer en errores.
26. Como integrante del equipo, quiero que el menú de usuario esté en un solo paquete compartido, para cambiarlo una vez y que se vea igual en todos los servicios.
27. Como integrante del equipo de un servicio, quiero seguir armando el header de mi servicio con mis propios elementos (logo, links, buscador) y solo agregar el menú compartido, para no perder lo que es propio de cada servicio.
28. Como integrante del equipo, quiero que las URLs de cada interfaz salgan de la configuración, para que el menú funcione en otros puertos o dominios sin tocar código.
29. Como integrante del equipo, quiero un mockup del menú en sus tres estados (visitante, con sesión, administrador) dentro del header de un servicio, para cumplir el entregable de mockups.

## Implementation Decisions

- **Paquete compartido `ticketera-ui`:** paquete nuevo del workspace uv, como `ticketera-auth` y `ticketera-assets`, que depende de Reflex y de `ticketera-auth`. Expone **solo el menú de usuario**: el componente (el ícono con su desplegable), la lógica que decide sus entradas y el estado de sesión que usa. No incluye header, logo ni otros links.
- **Cada servicio conserva su header:** identity, catalog, sales, payments, notifications y, cuando exista, el dashboard siguen armando su header con sus propios elementos (logo, links como "Mis entradas", el buscador de la landing de catalog) y agregan el menú compartido como último elemento, en el extremo derecho. En cada servicio solo se reemplazan "Mi cuenta", "Cerrar sesión", "Ingresar" y "Registrarse" por el componente. Las páginas que hoy no muestran la sesión (por ejemplo, la página de un evento en sales) suman el menú a su header.
- **Lógica del menú separada de la vista:** una función pura recibe si hay sesión, los roles, las URLs configuradas y qué páginas están disponibles, y devuelve las entradas del menú en orden (secciones y links). El componente solo la dibuja. Así la regla de quién ve qué se prueba sin Reflex.
- **Ícono:** `circle-user` de Lucide (incluido en Reflex), igual con y sin sesión. Con sesión se muestra con el color de acento de la marca tiketeAR. Lleva el nombre accesible "Cuenta".
- **Sin sesión:** el ícono es un link a la página de login de identity, con `next` en la URL actual. Desde las páginas de login y registro se conserva el `next` que ya traían. El menú no tiene formulario de login propio: la primera versión lo desplegaba en un popover y se quitó al probarla porque confundía.
- **Con sesión, orden del menú:**
  1. Sección "Servicios": una entrada por microservicio a su página de administración. Identity → administración de usuarios; catálogo; ventas; pagos → liquidaciones; notificaciones → envíos; dashboard. `admin` ve todas; `<servicio>:admin` (nombre definido en la spec del dashboard) ve solo la de su servicio. Mailpit no aparece.
  2. "Perfil" (la página de cuenta de identity) y "Cerrar sesión" (formulario nativo a `POST /api/v1/auth/logout`, como hoy).
- **Entrada condicionada a que la página exista:** "Dashboard" no aparece hasta que esa página exista. Se habilita con una marca de configuración, no con código nuevo en cada servicio. El menú no tiene entradas de cliente ni de owner: la primera versión las incluía y se quitaron al probarla.
- **"Mi saldo":** va en el header de payments, solo para `event_owner`, con los roles que ya resolvió el menú.
- **Sesión en páginas públicas:** el estado de sesión del paquete lee la cookie de acceso y la valida con el JWKS de identity, como ya hace catalog en su listado público. Si no hay cookie, si el token es inválido o si identity no responde, el menú se muestra como visitante, sin redirigir y sin romper la página. Las páginas que exigen sesión siguen usando `resolve_page_session` como hoy.
- **URLs de cada interfaz:** una variable por servicio, `TICKETERA_<SERVICIO>_UI_URL` (identity, catalog, sales, payments, notifications, dashboard), con valor por defecto `http://localhost:300N` según el número de orden del servicio. Compose se las pasa a todos los servicios con interfaz. Las variables que ya existen para la URL de identity se mantienen.
- **Destino después del login:** lo define `.scratch/navegacion/spec.md`. La primera versión mandaba siempre `next` y volvía a la página actual.
- **Comportamiento del desplegable:** abre con click o con Enter o Espacio sobre el ícono, se recorre con Tab, se cierra con Escape o con un click afuera, y el foco vuelve al ícono al cerrarse. Se usa el menú desplegable de Reflex (Radix), que ya resuelve estos comportamientos.
- **Mockup:** `docs/mockups/platform/` con el menú en sus tres estados dentro del header de un servicio de ejemplo: visitante con el ícono que lleva al login, cliente con su menú y administrador con la sección "Servicios".

## Testing Decisions

- **Qué es un buen test:** prueba lo que ve y puede hacer cada persona (qué entradas tiene el menú, adónde llevan, qué envían los formularios), no la estructura interna de los componentes.
- **Seam 1, lógica del menú (sin Reflex, la principal):** tests de la función pura por combinación de roles: visitante; `customer`; `event_owner`; `admin`; `sales:admin` solo; `admin` con `event_owner`; entradas ocultas porque su página no existe todavía; URLs tomadas de la configuración; orden de las secciones; Mailpit nunca aparece.
- **Seam 2, componente del menú renderizado:** compilar el menú a JSX y verificar el ícono con su nombre accesible, el link a la página de login y el formulario de logout. Prior art: los tests de páginas de catalog que comparan el render compilado (encabezado de visitante y con sesión).
- **Seam 3, header de payments:** el link "Mi saldo" depende del rol `event_owner`.
- **Servicios:** sin tests nuevos; se ajustan los tests de header que ya tienen (catalog, identity) para que verifiquen que su header incluye el menú compartido y conserva sus elementos propios.
- **Verificación con Docker:** desde una copia limpia, comprobar en el navegador los tres estados del menú en cada servicio, que cada header conserva sus elementos propios, el login desde el ícono con vuelta a la página, el logout y que un admin llegue a cada servicio desde "Servicios".

## Out of Scope

- Un header compartido: el logo, los links y el resto del header siguen siendo de cada servicio.
- Cambiar el flujo de login de identity, el registro o la recuperación de contraseña.
- Un formulario de login dentro del menú.
- Nombre, email o foto del usuario en el ícono o el menú. La primera versión preveía el email y se quitó al probarla.
- Las páginas de destino que todavía no existen (gestión de eventos de catalog, dashboard): solo se dejan previstas sus entradas.
- Notificaciones en el header (campana, avisos).

## Further Notes

- Se relaciona con la spec del dashboard (`.scratch/dashboard-de-estado/spec.md`), que define los roles `<servicio>:admin`, con la de navegación (`.scratch/navegacion/spec.md`), que define el destino al iniciar sesión, y con la spec de la landing de catalog (`.scratch/catalog-landing/spec.md`), cuyo buscador en el header queda en manos de catalog, junto al menú.
- El change toca varios servicios (identity por el claim, `ticketera-auth`, el paquete nuevo y el header de cada servicio), así que va por `feature/platform`.
- Orden sugerido: paquete `ticketera-ui` con la lógica del menú y el componente; incorporación del menú en el header de cada servicio; variables de URLs en compose y `.env.example`; mockup y README.

## Comments

- 2026-12-03: estado `done`; se implementó con `etapa1-platform-menu-usuario` (archivado). La parte de sales está en `sales-menu-usuario`.
