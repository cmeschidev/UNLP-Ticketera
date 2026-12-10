# Design

## Context

El motivo está en proposal.md ("Why") y las decisiones de negocio, en `.scratch/admin-sin-customer/`
(D1 a D7). Estado actual de sales, observado en el código:

| Operación | Dónde | Autorización hoy |
|---|---|---|
| `GET /api/v1/tickets` (mis entradas) | `presentation/api/compras.py`, `mis_tickets` | `require_roles("customer")` |
| `POST /api/v1/tickets/consulta` (detalle) | `compras.py`, `detalle_ticket` | `current_user`. Dueño o `admin` (ya existe). |
| `POST /api/v1/reservations` | `presentation/api/reservas.py` | `require_roles("customer")` |
| `POST /api/v1/reservations/{id}/checkout` | `compras.py`, `checkout` | `require_roles("customer")` |
| Página `/mis-entradas` | `presentation/pages/mis_entradas.py` | Solo sesión, sin mirar roles. Lee los tickets con el caso de uso `consultar_tickets().de_usuario`, no por la API. |
| Página `/eventos/{id}`, botón reservar | `pages/evento.py`, `reservar` | Sin `customer`: "Tu usuario no puede comprar entradas". |

Dos cosas se desprenden de la tabla:

- La página `/mis-entradas` ya le muestra sus tickets a cualquier usuario con sesión, un admin
  incluido. Lo único que no corresponde para un admin es el link "Ver el catálogo de eventos" cuando
  no tiene entradas.
- La API es la que bloquea al admin: `GET /api/v1/tickets` le responde 403.
- Al revés, reservar y pagar solo miran `customer`. El admin inicial tiene `[admin, customer]`, así
  que hoy puede comprar. "Pagar" en `/reservas/{id}` ni siquiera mira los roles: alcanza con que la
  reserva sea del usuario.

## Goals / Non-Goals

**Goals:**
- Que un usuario con `admin` y sin `customer` consulte sus entradas por la API y por la página.
- Que un usuario con `admin` no pueda reservar ni pagar, tenga o no `customer`, por la API y por las
  páginas.

**Non-Goals:**
- Agregar una restricción de rol a la página `/mis-entradas`. Hoy no tiene, y un usuario con solo
  `event_owner` (por ejemplo, alguien a quien le revocaron `customer`) sigue viendo sus tickets ahí,
  aunque la API le responda 403. Es una diferencia que ya existe y no aporta nada nuevo para este
  change, así que se deja como está.
- Que el admin vea los tickets de todos. Mis entradas sigue filtrando por el usuario del token.
- Mostrar "Mis entradas" en el header para el admin. El header solo lo muestra a un `customer`. El
  admin llega por la URL hasta que esté el menú (issue 03 de la spec, platform).

## Decisions

1. **`require_roles("customer", "admin")` en `mis_tickets`.** `require_roles` ya acepta varios roles
   (alcanza con tener uno), responde 401 al anónimo y 403 a un token de servicio. Así se mantiene la
   respuesta para `event_owner` sin `customer` (403) y para servicios. Alternativa descartada: usar
   `current_user` y filtrar a mano. Repite lo que `require_roles` ya resuelve y pierde el 403 para
   usuarios sin ninguno de los dos roles, que la spec mantiene.
2. **El link de compra en `/mis-entradas` depende de si el usuario puede comprar.** La regla
   visible es "si podés comprar, te ofrecemos el catálogo". Así, quien no puede comprar, por el
   motivo que sea, no ve un link a una compra que sales le va a rechazar. Se agrega al State un
   campo `puede_comprar: bool`. Se calcula en `on_load` con `puede_comprar(session.principal.roles)`
   (decisión 3), a partir de la sesión que la página ya resuelve, y no de los `roles` del header. El
   header los carga en silencio y deja `[]` si algo falla. El componente usa
   `rx.cond(M.puede_comprar, link)`.
3. **Sales aplica D1 sin esperar a identity: `admin` gana sobre `customer`.** Una sola función,
   `puede_comprar(roles)` en `presentation/roles.py`, devuelve verdadero si el usuario tiene
   `customer` y no tiene `admin`. La usan:
   - `require_comprador`, una dependencia de FastAPI que envuelve `require_roles("customer")` (401
     al anónimo, 403 a un servicio o a quien no tiene `customer`) y además responde 403 si hay
     `admin`. La usan `POST /api/v1/reservations` y el checkout.
   - las páginas: "Reservar" en `/eventos/{id}`, "Pagar" en `/reservas/{id}` y el link de
     `/mis-entradas`. En las dos primeras el mensaje es "Tu usuario no puede comprar entradas."

   Alternativa descartada: esperar al issue 02 (identity quita `customer` al asignar `admin`). En la
   prueba con Docker, el admin inicial pudo comprar. Además, un token emitido antes del cambio en
   identity seguiría permitiendo comprar hasta vencer. Con la regla en sales, el issue 02 pasa a ser
   una cuestión de datos coherentes y deja de ser la única barrera.
   `GET /api/v1/reservations/mine` no cambia, porque ver las reservas propias no es comprar.
4. **La descripción OpenAPI** de `GET /api/v1/tickets` pasa de "Requiere el rol `customer`" a
   "Requiere el rol `customer` o `admin`". El test de OpenAPI revisa que la descripción lo diga.

Aspectos de arquitectura que la configuración del proyecto pide para cada change:

- **Servicios y bounded contexts:** solo sales, capa `presentation` (API y páginas). Agregados
  `Orden` y `Ticket`, solo en lectura. No hay eventos de dominio nuevos ni cambiados.
- **Contratos:** `GET /api/v1/tickets`. Método y ruta iguales, sin request body. La respuesta 200
  sigue siendo `list[TicketOut]`. Errores: 401 sin token, 403 con un token de servicio o sin
  `customer` ni `admin`, 422 si el id del token no es un UUID (sin cambios). El cambio solo amplía
  quién puede llamarlo, así que no es incompatible y no lleva `/api/v2`.
- **Roles por operación:**

  | Operación | Roles |
  |---|---|
  | `GET /api/v1/tickets` | `customer` o `admin` (antes solo `customer`) |
  | Reservar y pagar (API y páginas) | `customer` y sin `admin` (antes solo `customer`) |
  | Detalle de un ticket | dueño, o `admin` para cualquiera (sin cambios) |
  | Página `/mis-entradas` | sesión (sin cambios); link de compra solo si puede comprar |

- **Otros servicios:** no se suman llamadas. La página resuelve la sesión con identity como hoy. Si
  identity no responde, muestra "No se pudieron consultar tus entradas", sin cambios.
- **Caché:** no se cachea nada nuevo. Mis entradas sigue con `Cache-Control: no-store`, porque son
  datos privados de cada usuario.
- **Concurrencia e idempotencia:** no aplica. Son lecturas, y las operaciones que modifican algo no
  cambian.
- **docker-compose:** sin contenedores, puertos, healthchecks ni datos demo nuevos. Hoy todo admin
  tiene `customer`, así que para verificar con Docker hay que quitárselo a mano (ver Migration Plan).

## Risks / Trade-offs

- [El admin ve "Mis entradas" solo escribiendo la URL] → aceptado hasta el issue 03, que agrega la
  entrada en el menú.
- [Un admin con `customer` deja de poder comprar apenas se despliega sales] → es lo que se busca
  (D1). Si tenía una reserva `PENDIENTE`, no la puede pagar: vence sola y libera el inventario.
- [El header todavía muestra "Mis reservas" a un admin con `customer` que tenga reservas
  pendientes] → aceptado: ver sus reservas no es comprar. Deja de pasar cuando identity le quite
  `customer` (issue 02).

## Migration Plan

Sin migraciones ni datos. Se despliega reconstruyendo la imagen de sales. El rollback es revertir el
commit (ver proposal, "Rollback").

Para verificar con Docker:

1. Con `admin@ticketera.local` (que tiene `admin` y `customer`), intentar reservar. La página
   muestra "Tu usuario no puede comprar entradas." y la API responde 403.
2. Con `cliente@ticketera.local`, comprar una entrada.
3. Con el admin, en `http://localhost:3001/admin/usuarios`, asignarle `admin` al cliente.
4. Con el cliente, cerrar sesión y volver a entrar, para que el token nuevo tenga `admin`. El
   cliente ve su entrada en `/mis-entradas` sin el link al catálogo, y no puede reservar.

`docker compose down -v` deja todo como al principio.
