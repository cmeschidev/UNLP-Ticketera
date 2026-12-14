# Spec: navegación, URL de inicio por rol y restricción de compra

Status: done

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
7. Como administrador de un solo servicio, quiero llegar a la página de administración de mi servicio al iniciar sesión, si existe una que acepte mi rol, y no a un aviso de falta de permiso.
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
24. Como event owner, mientras la página de mis eventos no exista, quiero llegar al catálogo al iniciar sesión y no a un error ni a "Mis entradas".
25. Como cliente sin entradas, quiero llegar a "Mis entradas" vacía con un link al catálogo, para saber qué hacer.
26. Como usuario sin ninguno de esos roles, quiero llegar al catálogo al iniciar sesión, para no quedar en una página que no puedo usar.
27. Como usuario, quiero que un destino que no es de tiketeAR se ignore y me lleve a mi inicio, para que un link malicioso no me saque del sitio.
28. Como usuario cuya sesión no acepta un servicio, quiero ver el formulario de login y no un ida y vuelta sin fin entre páginas.
29. Como usuario que entra a una página sin permiso, quiero ver un aviso, para entender por qué no veo el contenido.
30. Como administrador, quiero que "Servicios" no tenga entradas que lleven a páginas sin administración.
31. Como event owner, quiero seguir viendo "Mi saldo" en payments, y como cliente, "Mis reservas" en el header, porque se usan en ese contexto.
32. Como administrador de un servicio que también es cliente, quiero seguir pudiendo comprar, porque no soy administrador general ni event owner.
33. Como cliente al que le aprueban el rol de event owner con un pago ya iniciado, quiero que esa compra termine, para no perder lo que pagué.
34. Como cliente al que le aprueban el rol de event owner con una reserva sin pagar, quiero que el rechazo del pago me explique el motivo.
35. Como persona a la que le quitan el rol de event owner, quiero volver a comprar sin hacer otro trámite.
36. Como cliente de la API de sales, quiero un 403 con un motivo claro cuando la cuenta no puede comprar, para distinguirlo de la falta del rol `customer`.
37. Como integrante del equipo, quiero que las URLs salgan de la configuración, para que la navegación funcione en otros puertos o dominios.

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
| 2 | `identity:admin` | identity `/admin/usuarios`. Los demás `<servicio>:admin` se omiten mientras su servicio no tenga una página de administración que los acepte: `/simulador` y `/envios` hoy exigen `admin` |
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
- **"Servicios":** Catálogo lleva a `/events` y Ventas se oculta hasta tener una página de administración. Pagos y Notificaciones las ve solo `admin`, porque sus páginas no aceptan a `payments:admin` ni a `notifications:admin`. Como consecuencia, quien solo tiene uno de esos roles o `sales:admin` no ve la sección por ahora.
- **Headers:** se quitan "Inicio" (lo cubre el logo), "Configuración" (lo cubre "Servicios") y "Mis entradas" (pasa al menú). Siguen "Mis reservas" y "Mi saldo".
- **Perfil (`/cuenta`):** muestra un link a "Mis entradas" a quien tiene `customer` junto con `admin` o `event_owner`, sin consultar a sales.

### Restricción de compra (sales)

- **Quién no compra:** un usuario con `admin` o `event_owner`, aunque tenga `customer`. Los `<servicio>:admin` con `customer` compran. (2026-12-03: los roles dejan de acumularse: `admin` y `event_owner` nunca tienen `customer`, y la semilla cambia. Ver la revisión de decisiones en `.scratch/admin-sin-customer/spec.md`.)
- **API:** crear una reserva e iniciar el pago responden 403 con un mensaje que explica el motivo. Consultar las reservas propias y ver las entradas propias sigue permitido.
- **Rol recibido con una compra en curso:** si la reserva no inició el pago, el inicio se rechaza y la reserva vence sola. Un pago ya iniciado sigue su curso.
- **Página del evento:** muestra la disponibilidad y, en lugar de la acción de reservar, "Las cuentas de organizador o administrador no pueden comprar entradas".
- **Reversible:** al quitarle el rol, la cuenta vuelve a comprar, porque conserva `customer`. Rige el token: el cambio se ve al renovarlo.
- **Entradas anteriores:** se conservan y se pueden usar.
- **Cortesías y transferencias (Etapa III):** un event owner o un administrador puede recibirlas.

### Cambios en otros trabajos

- **`etapa1-catalog-solicitud-event-owner` (propuesto, sin implementar):** la página donde se pide el rol avisa "Si se aprueba, esta cuenta no va a poder comprar entradas; las que ya tenés se conservan".
- **`etapa1-catalog-landing`:** su header no tiene accesos propios de ingreso ni de cuenta (los da el menú) y el redirect de `/` de catalog llega con la navegación.

## Testing Decisions

- **Qué es un buen test:** prueba adónde llega cada persona y qué puede hacer, no la estructura de los componentes.
- **Seam 1, reglas puras de `ticketera-ui`:** la única matriz completa de roles. URL de inicio (cada rol solo, `admin` con otros, `event_owner` con `customer`, `identity:admin` y cada uno de los demás `<servicio>:admin`, solos y con `customer`, sin roles), con la marca encendida y apagada; entradas del menú y su orden; cuándo el ícono manda `next`; URLs tomadas de la configuración. Prior art: los tests de las entradas del menú.
- **Seam 2, API HTTP de identity y de sales con base real (testcontainers):**
  - identity: el login sin `next` usa la URL de inicio (un caso por destino, sin repetir la matriz), con uno permitido lo respeta y con uno de otro origen o `javascript:` lo ignora; renovación y cierre de sesión. Prior art: los tests de login por formulario, renovación y logout, donde cambia el caso "sin `next` va a mi cuenta".
  - sales: reservar e iniciar el pago con `customer`; 403 con `customer` + `event_owner` y con `customer` + `admin`, sin crear la reserva ni la orden; permitido con `customer` + `sales:admin`; consultar reservas y ver entradas sigue permitido; rol recibido entre la reserva y el pago; pago ya iniciado que termina. Prior art: los tests de la API de reservas y de compras.
- **Seam 3, páginas de cada servicio (State y render compilado):** el logo enlaza a `/events` y están los links que quedan y no los que se quitan; `/` redirige sin pedir sesión; en identity, `/login` con y sin sesión vigente, el caso sin bucles, el `next` del registro y el link de `/cuenta`; en sales, el mensaje en lugar de la acción de reservar, con la disponibilidad visible. Prior art: los tests de encabezado de cada servicio, los de páginas de identity y los de la página del evento de sales. Se quitan los de las páginas de prueba.
- **Verificación con Docker:** desde una copia limpia, en el navegador: login de cada usuario demo desde `/events` y desde un evento, logo y `/` en las cinco interfaces, cierre de sesión, registro desde un evento, menú por rol e intento de compra del owner y del admin.

## Out of Scope

- La página `/owner/events` (`etapa1-catalog-gestion-eventos`) y los dashboards.
- Roles excluyentes en identity o cambios en la semilla de usuarios.
- Un header compartido completo.
- Avisar de la restricción de compra en el email de aprobación del rol.
- Páginas de administración de catalog y sales.
- Cambiar `/cuenta` más allá del link a las entradas.

## Further Notes

- **Coordinación:** la navegación toca la página pública y la inicial de catalog, donde se suman las páginas del owner, y los headers de sales. Conviene acordar el orden con jaque12 y leojm27.
- **Orden:** los dos changes son independientes. En la navegación: funciones y logo en `ticketera-ui`; destinos de identity; headers y raíces de cada servicio; variables en compose y `.env.example`; README y mockups.
- **Mockups:** se actualiza `docs/mockups/platform/menu-usuario.svg` y se agrega el estado de "no puede comprar" de la página del evento.

## Comments

- 2026-12-03: estado `done`. Se implementó con `etapa1-platform-navegacion` y `etapa1-sales-restriccion-compra`, ambos archivados. El aviso en la página de solicitud del rol queda para `etapa1-catalog-solicitud-event-owner`.
