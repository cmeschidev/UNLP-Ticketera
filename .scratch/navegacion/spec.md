# Spec: navegación, URL de inicio por rol y restricción de compra

Status: ready-for-agent

Etapa I (mejora transversal de la interfaz y regla de venta). Surge de una entrevista con `/grill-me`
del 2026-11-25. Changes sugeridos: `etapa1-platform-navegacion` y `etapa1-sales-restriccion-compra`.

Reemplaza el destino por rol al iniciar sesión de la spec del dashboard y modifica la spec del menú de
usuario y la de la landing de catalog, que ya están corregidas para no contradecirla.

## Problem Statement

tiketeAR se reparte en cinco interfaces y no tiene una entrada única: la raíz de cada servicio muestra
una página de prueba que exige sesión, y el logo del header lleva al catálogo en algunas páginas y en
otras no es un link. Al iniciar sesión sin un destino, todos llegan a "Mi cuenta" de identity, que no
es donde trabaja nadie. Como el ícono de login devuelve siempre a la página actual, quien entra por el
catálogo vuelve al catálogo y tiene que encontrar solo su página. Los accesos a las páginas de cada rol
son desparejos: "Configuración" aparece en una sola página y "Mis eventos" no existe.

Además, un event owner o un administrador puede comprar entradas, porque sales exige solo el rol
`customer` y toda cuenta lo tiene.

## Solution

La página `/events` de catalog es la entrada a toda la aplicación: el logo de todos los headers lleva
ahí, igual que la raíz de cada servicio y el cierre de sesión. Al iniciar sesión, cada persona llega a
su **URL de inicio** según sus roles: administración de usuarios para el administrador, sus eventos
para el event owner y sus entradas para el cliente. Si una página protegida le pidió la sesión, o si
estaba mirando un evento, vuelve ahí. El menú de usuario permite volver a esas páginas desde cualquier
servicio.

Los event owners y los administradores no compran entradas: sales lo rechaza y la página del evento lo
explica.

## User Stories

1. Como visitante, quiero que la entrada a tiketeAR sea el catálogo de eventos, para ver la oferta sin iniciar sesión.
2. Como visitante, quiero que el logo me lleve siempre al catálogo, desde cualquier página de cualquier servicio, para volver al punto de partida.
3. Como visitante que abre la raíz de cualquier servicio, quiero llegar al catálogo, para no encontrarme con páginas de prueba.
4. Como administrador, quiero llegar a la administración de usuarios al iniciar sesión, para empezar a trabajar.
5. Como event owner, quiero llegar a mis eventos al iniciar sesión, para gestionarlos.
6. Como cliente, quiero llegar a mis entradas al iniciar sesión, para tenerlas a mano.
7. Como administrador de un solo servicio, quiero llegar a la página de administración de mi servicio al iniciar sesión.
8. Como persona con varios roles, quiero que el destino siga una prioridad clara, para saber siempre adónde voy a llegar.
9. Como visitante que está mirando un evento, quiero volver a ese evento después de iniciar sesión, para seguir con la compra.
10. Como visitante que se registra desde un evento, quiero volver a ese evento después de ingresar, para no tener que buscarlo de nuevo.
11. Como persona que abrió una página que pedía sesión, quiero volver a esa página después de ingresar, para no perder lo que estaba haciendo.
12. Como usuario con sesión que abre la página de login, quiero ir directo a mi inicio, para no ingresar dos veces.
13. Como usuario que cierra sesión, quiero volver al catálogo, para seguir navegando como visitante.
14. Como event owner, quiero una entrada "Mis eventos" en el menú de usuario, para volver a mis eventos desde cualquier servicio.
15. Como cliente, quiero una entrada "Mis entradas" en el menú de usuario, para llegar a mis entradas desde cualquier servicio.
16. Como administrador, quiero llegar a la administración de usuarios desde "Servicios", sin otro link que haga lo mismo.
17. Como event owner o administrador que compró entradas antes de tener ese rol, quiero un link a mis entradas en mi perfil, para poder usarlas.
18. Como event owner, quiero no ver links a páginas que todavía no existen, para no caer en errores.
19. Como organización, quiero que los event owners y los administradores no puedan comprar entradas.
20. Como event owner o administrador, quiero que la página de un evento me explique por qué no puedo comprar, para no creer que es una falla.
21. Como cliente que pide ser event owner, quiero saber antes de pedirlo que voy a dejar de poder comprar con esa cuenta, para decidir informado.
22. Como event owner o administrador, quiero poder recibir una cortesía o una entrada transferida, porque no la estoy comprando.
23. Como integrante del equipo, quiero que la regla de la URL de inicio esté en un solo lugar, para que el login y el menú no se contradigan.

## Implementation Decisions

### Entrada y logo

- **Entrada única:** `/events` de catalog, pública.
- **Logo:** en todos los headers es un link a `/events` de catalog, con la URL configurada de su interfaz. Lo provee `ticketera-ui` como componente, para que los headers no lo repitan. El resto del header sigue siendo de cada servicio.
- **Raíces:** la `/` de identity, catalog, sales, payments y notifications redirige a `/events` de catalog, sin pedir sesión. Se quitan las páginas de prueba. Cambian las specs `service-base` de esos servicios que las describen, sus tests y los pasos del README que las usan.
- **Cierre de sesión:** lleva a `/events` de catalog, tanto desde el menú como desde "Mi cuenta".

### URL de inicio

- **Regla única:** una función pura de `ticketera-ui` recibe los roles y la configuración, y devuelve la URL. La usa identity para redirigir. El menú toma de la misma configuración las URLs de sus entradas. Las URLs salen de las variables `TICKETERA_<SERVICIO>_UI_URL` que ya existen.
- **Prioridad:** la primera que corresponda.

| Orden | Rol | URL de inicio |
|---|---|---|
| 1 | `admin` | identity `/admin/usuarios` |
| 2 | `<servicio>:admin` | identity `/admin/usuarios`, payments `/simulador` o notifications `/envios`. Con varios, en el orden del menú "Servicios". `catalog:admin` y `sales:admin` se omiten mientras esos servicios no tengan página de administración |
| 3 | `event_owner` | catalog `/owner/events` |
| 4 | `customer` | sales `/mis-entradas` |
| 5 | Ninguno de los anteriores | catalog `/events` |

- **"Mis eventos" condicionada:** `/owner/events` es parte de `etapa1-catalog-gestion-eventos` y todavía no existe. La marca `TICKETERA_MENU_MIS_EVENTOS`, apagada por defecto, la habilita, como `TICKETERA_MENU_DASHBOARD` con el dashboard. Apagada, la URL de inicio del `event_owner` es `/events`, sin pasar al rol `customer`. Compose la pasa a todos los servicios con interfaz y el change que agregue la página la enciende.
- **Dashboards:** no son destino del login. Cuando existan, se entra por un link: el menú "Servicios" para quienes administran y un link en el header o en sus páginas para el event owner.

### Destino después del login

- **`next` explícito y permitido:** se respeta, como hoy. Es el caso de una página protegida que exigió la sesión.
- **Ícono de login del menú:** omite `next` en `/events` de catalog y en la `/` de cualquier servicio; en las demás páginas, por ejemplo la de un evento, lo sigue mandando. En las páginas de login y registro conserva el que ya traían.
- **Sin `next`, o con uno no permitido:** la URL de inicio. Reemplaza a `/cuenta` en el login y en la renovación de sesión. En el cierre de sesión, sin `next` sigue respondiendo 204 y con uno no permitido va a `/events` de catalog.
- **`/login` con un access token vigente:** redirige al `next` permitido o a la URL de inicio. Con el access token vencido muestra el formulario.
- **Sin bucles:** si una página mandó al login porque no aceptó la sesión, `/login` muestra el formulario aunque identity considere vigente el token. El mecanismo se define en el design.
- **Registro:** conserva el `next` al pasar entre login y registro, en los dos sentidos, y al volver al login con la cuenta creada. Se valida como siempre.
- **Sin permiso:** la página sigue mostrando su aviso, sin redirigir.

### Menú y headers

- **Menú con sesión, en orden:** "Servicios" (administradores), "Mis eventos" (`event_owner`, con la marca encendida), "Mis entradas" (`customer` sin `admin` ni `event_owner`), "Perfil" y "Cerrar sesión". Decide solo con los roles del token, sin consultar a otros servicios.
- **"Servicios":** Catálogo lleva a `/events` y Ventas se oculta hasta tener una página de administración. Como consecuencia, quien solo tiene `sales:admin` no ve la sección por ahora.
- **Headers:** se quitan "Inicio" (lo cubre el logo), "Configuración" (lo cubre "Servicios") y "Mis entradas" (pasa al menú). Siguen "Mis reservas" y "Mi saldo".
- **Perfil (`/cuenta`):** muestra un link a "Mis entradas" a quien tiene `customer` junto con `admin` o `event_owner`, sin consultar a sales.

### Restricción de compra (sales)

- **Quién no compra:** un usuario con `admin` o `event_owner`, aunque tenga `customer`. Los roles se siguen acumulando y la semilla no cambia. Los `<servicio>:admin` con `customer` compran.
- **API:** crear una reserva e iniciar el pago responden 403 con un mensaje que explica el motivo. Consultar las reservas propias y ver las entradas propias sigue permitido.
- **Rol recibido con una compra en curso:** si la reserva no inició el pago, el inicio se rechaza y la reserva vence sola. Un pago ya iniciado sigue su curso.
- **Página del evento:** muestra la disponibilidad y, en lugar de la acción de reservar, "Las cuentas de organizador o administrador no pueden comprar entradas".
- **Reversible:** al quitarle el rol, la cuenta vuelve a comprar, porque conserva `customer`. Rige el token: el cambio se ve al renovarlo.
- **Entradas anteriores:** se conservan y se pueden usar.
- **Cortesías y transferencias (Etapa II):** un event owner o un administrador puede recibirlas.

### Cambios en otros trabajos

- **`etapa1-catalog-solicitud-event-owner` (propuesto, sin implementar):** la página donde se pide el rol avisa "Si se aprueba, esta cuenta no va a poder comprar entradas; las que ya tenés se conservan".
- **`etapa1-catalog-landing`:** su header no tiene accesos propios de ingreso ni de cuenta (los da el menú) y el redirect de `/` de catalog llega con la navegación.

## Testing Decisions

- **Qué es un buen test:** prueba adónde llega cada persona y qué puede hacer, no la estructura de los componentes.
- **Seam 1, funciones puras de `ticketera-ui` (la principal):** URL de inicio por combinación de roles (cada rol solo, `admin` con otros, `event_owner` con `customer`, varios `<servicio>:admin`, solo `sales:admin`, sin roles), con la marca encendida y apagada, y URLs tomadas de la configuración; entradas del menú por combinación; cuándo el ícono manda `next`.
- **Seam 2, API de identity:** login con cada combinación de roles, sin `next`, con uno permitido y con uno no permitido (otro origen, `javascript:`); renovación y cierre de sesión.
- **Seam 3, páginas de identity:** `/login` con y sin sesión vigente, el caso sin bucles, `next` conservado en el registro, link de `/cuenta`.
- **Seam 4, headers renderizados de cada servicio:** el logo enlaza a `/events` con la URL configurada, están los links que quedan y no los que se quitan; `/` redirige sin pedir sesión.
- **Seam 5, API de sales con base real (testcontainers):** reservar e iniciar el pago con `customer`; 403 con `customer` + `event_owner` y con `customer` + `admin`, sin crear la reserva ni la orden; permitido con `customer` + `sales:admin`; consultar reservas y ver entradas sigue permitido; rol recibido entre la reserva y el pago.
- **Seam 6, State de la página del evento:** mensaje en lugar de la acción de reservar para owner y admin, y disponibilidad visible.
- **Verificación con Docker:** desde una copia limpia, en el navegador: login de cada usuario demo desde `/events` y desde un evento, logo y `/` en las cinco interfaces, cierre de sesión, registro desde un evento, menú por rol e intento de compra del owner y del admin.

## Out of Scope

- La página `/owner/events` (`etapa1-catalog-gestion-eventos`) y los dashboards.
- Roles excluyentes en identity o cambios en la semilla de usuarios.
- Un header compartido completo.
- Avisar de la restricción de compra en el email de aprobación del rol.
- Páginas de administración de catalog y sales.
- Cambiar `/cuenta` más allá del link a las entradas.

## Further Notes

- **Coordinación:** la navegación toca `eventos.py` e `inicio.py` de catalog, donde se agregan las páginas del owner, y los headers de sales. Conviene acordar el orden con jaque12 y leojm27.
- **Orden:** los dos changes son independientes. En la navegación: funciones y logo en `ticketera-ui`; destinos de identity; headers y raíces de cada servicio; variables en compose y `.env.example`; README y mockups.
- **Mockups:** se actualiza `docs/mockups/platform/menu-usuario.svg` y se agrega el estado de "no puede comprar" de la página del evento.
