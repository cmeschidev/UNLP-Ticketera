# Spec: menú de usuario en el header

Status: ready-for-agent

Etapa I (mejora transversal de la interfaz). Surge de una entrevista con `/grill-me` del
2026-11-23. Change sugerido: `etapa1-platform-menu-usuario`.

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
usuario** compartido: un ícono de persona. Sin sesión, el ícono despliega un formulario de login
(email y contraseña) y un link para registrarse; al ingresar, la persona vuelve a la página donde
estaba. Con sesión, el ícono aparece resaltado y despliega un menú con el email de quien está
conectado, las entradas propias de su rol (por ejemplo "Mis entradas" o "Mi saldo"), una sección
"Servicios" con una entrada por microservicio para quien administra, y al final "Perfil" y "Cerrar
sesión". El menú vive en un paquete compartido del workspace, así que se escribe una vez y se ve
igual en todos los servicios.

## User Stories

1. Como visitante, quiero ver un ícono de persona en el header, para saber dónde iniciar sesión sin buscar un link de texto.
2. Como visitante, quiero que al hacer click en el ícono se despliegue un formulario de login, para ingresar sin salir de la página en la que estoy.
3. Como visitante, quiero volver a la misma página después de ingresar desde el menú, para seguir lo que estaba haciendo (por ejemplo, la compra de un evento).
4. Como visitante, quiero un link "Registrarse" en el desplegable, para crear una cuenta si todavía no tengo.
5. Como visitante, quiero ver el error en la página de login de identity si me equivoco de contraseña, para corregirlo y reintentar.
6. Como usuario con sesión, quiero que el ícono se vea resaltado, para darme cuenta de un vistazo de que estoy conectado.
7. Como usuario con sesión, quiero ver en el menú con qué email estoy conectado, para no confundir cuentas.
8. Como usuario con sesión, quiero una entrada "Perfil", para ver y editar mi cuenta en identity.
9. Como usuario con sesión, quiero una entrada "Cerrar sesión", para salir de la plataforma desde cualquier servicio.
10. Como cliente, quiero una entrada "Mis entradas" en el menú, para llegar a mis tickets desde cualquier página.
11. Como event owner, quiero una entrada "Mis eventos" en el menú, para llegar a la gestión de mis eventos desde cualquier página.
12. Como event owner, quiero una entrada "Mi saldo" en el menú, para ver lo que me deben las ventas.
13. Como administrador, quiero una sección "Servicios" en el menú con una entrada por microservicio, para llegar a la administración de cada uno sin conocer sus puertos ni rutas.
14. Como administrador, quiero que la entrada de identity me lleve a la administración de usuarios, para gestionar cuentas y roles.
15. Como administrador, quiero que la entrada de pagos me lleve a las liquidaciones, para operar los pagos a los owners.
16. Como administrador, quiero que la entrada de notificaciones me lleve a sus envíos, para revisar qué se mandó.
17. Como administrador, quiero entradas a catálogo y ventas, para llegar también a esos servicios.
18. Como administrador, quiero una entrada al dashboard cuando exista, para llegar al tablero central.
19. Como administrador de un solo servicio (`<servicio>:admin`), quiero ver solo la entrada de mi servicio en "Servicios", para no ver opciones que no puedo usar.
20. Como usuario con varios roles (por ejemplo admin y event owner), quiero ver juntas las entradas de todos mis roles, para no tener que cambiar de cuenta.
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
- **Lógica del menú separada de la vista:** una función pura recibe si hay sesión, el email, los roles, las URLs configuradas y qué páginas están disponibles, y devuelve las entradas del menú en orden (secciones y links). El componente solo la dibuja. Así la regla de quién ve qué se prueba sin Reflex.
- **Ícono:** `circle-user` de Lucide (incluido en Reflex), igual con y sin sesión. Con sesión se muestra con el color de acento de la marca tiketeAR. Lleva el nombre accesible "Cuenta".
- **Sin sesión:** el desplegable contiene un formulario HTML nativo con email y contraseña que envía a `POST /api/v1/auth/login/form` de identity, con `next` en la URL actual. Es el mismo mecanismo de la página de login: la respuesta 303 deja las cookies `HttpOnly`. Debajo, el link "Registrarse" a la página de registro de identity. Si las credenciales son incorrectas, identity responde como hoy, con su página `/login` y el mensaje de error; el desplegable no muestra errores en el lugar.
- **Con sesión, orden del menú:**
  1. "Sesión iniciada como \<email\>".
  2. Entradas por rol: `customer` → "Mis entradas" (sales); `event_owner` → "Mis eventos" (catalog) y "Mi saldo" (payments).
  3. Sección "Servicios": una entrada por microservicio a su página de administración. Identity → administración de usuarios; catálogo; ventas; pagos → liquidaciones; notificaciones → envíos; dashboard. `admin` ve todas; `<servicio>:admin` (nombre definido en la spec del dashboard) ve solo la de su servicio. Mailpit no aparece.
  4. "Perfil" (la página de cuenta de identity) y "Cerrar sesión" (formulario nativo a `POST /api/v1/auth/logout`, como hoy).
- **Entradas condicionadas a que la página exista:** "Mis eventos" (gestión de eventos de catalog) y "Dashboard" no aparecen hasta que esas páginas existan. Se habilitan con una marca de configuración por entrada, no con código nuevo en cada servicio.
- **Email en el token:** identity agrega el claim `email` al access token de usuario. `ticketera-auth` lo expone en `Principal` como opcional; los tokens de servicio no lo llevan. Si un token viejo no lo trae, el menú se muestra sin esa línea.
- **Sesión en páginas públicas:** el estado de sesión del paquete lee la cookie de acceso y la valida con el JWKS de identity, como ya hace catalog en su listado público. Si no hay cookie, si el token es inválido o si identity no responde, el menú se muestra como visitante, sin redirigir y sin romper la página. Las páginas que exigen sesión siguen usando `resolve_page_session` como hoy.
- **URLs de cada interfaz:** una variable por servicio, `TICKETERA_<SERVICIO>_UI_URL` (identity, catalog, sales, payments, notifications, dashboard), con valor por defecto `http://localhost:300N` según el número de orden del servicio. Compose se las pasa a todos los servicios con interfaz. Las variables que ya existen para la URL de identity se mantienen.
- **Destino después del login:** el login desde el menú siempre trae `next`, así que vuelve a la página actual. La redirección al tablero según el rol que define la spec del dashboard aplica solo al login sin `next` (la página `/login` de identity entrada directamente).
- **Comportamiento del desplegable:** abre con click o con Enter o Espacio sobre el ícono, se recorre con Tab, se cierra con Escape o con un click afuera, y el foco vuelve al ícono al cerrarse. Se usa el menú desplegable de Reflex (Radix), que ya resuelve estos comportamientos.
- **Mockup:** `docs/mockups/platform/` con el menú en sus tres estados dentro del header de un servicio de ejemplo: visitante con el formulario desplegado, cliente con su menú y administrador con la sección "Servicios".

## Testing Decisions

- **Qué es un buen test:** prueba lo que ve y puede hacer cada persona (qué entradas tiene el menú, adónde llevan, qué envían los formularios), no la estructura interna de los componentes.
- **Seam 1, lógica del menú (sin Reflex, la principal):** tests de la función pura por combinación de roles: visitante; `customer`; `event_owner`; `admin`; `sales:admin` solo; `admin` con `event_owner`; usuario sin email en el token; entradas ocultas porque su página no existe todavía; URLs tomadas de la configuración; orden de las secciones; Mailpit nunca aparece.
- **Seam 2, componente del menú renderizado:** compilar el menú a JSX y verificar el ícono con su nombre accesible, el formulario de login con la acción de identity y el `next` de la página actual, el link de registro y el formulario de logout. Prior art: los tests de páginas de catalog que comparan el render compilado (encabezado de visitante y con sesión).
- **Seam 3, claim `email` en identity:** los tests existentes de emisión de tokens verifican que el access token de usuario trae `email` y que el de servicio no; `ticketera-auth` lo expone en `Principal` cuando está y queda vacío cuando falta.
- **Servicios:** sin tests nuevos; se ajustan los tests de header que ya tienen (catalog, identity) para que verifiquen que su header incluye el menú compartido y conserva sus elementos propios.
- **Verificación con Docker:** desde una copia limpia, comprobar en el navegador los tres estados del menú en cada servicio, que cada header conserva sus elementos propios, el login desde el desplegable con vuelta a la página, el logout y que un admin llegue a cada servicio desde "Servicios".

## Out of Scope

- Un header compartido: el logo, los links y el resto del header siguen siendo de cada servicio.
- Cambiar el flujo de login de identity, el registro o la recuperación de contraseña.
- Mostrar el error de credenciales dentro del desplegable (requeriría un login por API desde la página).
- Nombre o foto del usuario en el ícono (solo email en el menú).
- Las páginas de destino que todavía no existen (gestión de eventos de catalog, dashboard): solo se dejan previstas sus entradas.
- Notificaciones en el header (campana, avisos).

## Further Notes

- Se relaciona con la spec del dashboard (`.scratch/dashboard-de-estado/spec.md`), que define los roles `<servicio>:admin` y el destino por rol al iniciar sesión, y con la spec de la landing de catalog (`.scratch/catalog-landing/spec.md`), cuyo buscador en el header queda en manos de catalog, junto al menú.
- El change toca varios servicios (identity por el claim, `ticketera-auth`, el paquete nuevo y el header de cada servicio), así que va por `feature/platform`.
- Orden sugerido: claim `email` en identity y `ticketera-auth`; paquete `ticketera-ui` con la lógica del menú y el componente; incorporación del menú en el header de cada servicio; variables de URLs en compose y `.env.example`; mockup y README.
