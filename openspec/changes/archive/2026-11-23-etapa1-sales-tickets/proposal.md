# Proposal

## Why

Con `etapa1-sales-checkout` el cliente ya compra y ve sus entradas en "Mis entradas", pero solo como
una lista: no puede abrir una entrada puntual para mostrarla o revisarla, y no hay un endpoint para
consultar un ticket por su código público. Este change agrega el detalle de una entrada, por API y
en la interfaz de sales, sin adelantar el documento con QR (que el modelo de datos ubica en la
Etapa III).

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Completa la parte de "compra de tickets" que el
cliente consulta después de pagar (sus entradas numeradas o generales), con la API autenticada para
`customer` y el mockup de la pantalla nueva.

## What Changes

- `POST /api/v1/tickets/consulta` (dueño o `admin`): el detalle de un ticket por su código público
  (UUID), que viaja en el cuerpo y no en la URL, para que no quede en la bitácora de solicitudes ni
  en el historial. Un código inexistente o de otro usuario responde 404 `TICKET_NOT_FOUND`, sin
  revelar si existe; un cuerpo inválido, 422.
- Página `/entradas` en la interfaz de sales, sin el código en la URL: la entrada se elige en "Mis
  entradas" o en la compra y el código queda en el estado de la sesión. Muestra el evento (nombre,
  fecha y hora de inicio y fin), el sector, el lugar (fila y asiento, o "General"), el estado, el
  precio pagado, el código y links a la compra y a "Mis entradas". Una entrada ajena o inexistente
  muestra "Entrada no encontrada"; sin entrada elegida, vuelve a "Mis entradas".
- `/mis-entradas` y `/compra/{orden_id}` dan acceso al detalle de cada ticket.
- Mockup nuevo `docs/mockups/sales/entrada.svg` y la ruta en `docs/mockups/sales/README.md`.
- README "Cómo levantar y verificar": abrir el detalle de una entrada después de la compra demo y el
  `curl` del endpoint.

Fuera de alcance: que el middleware de `ticketera-logging` guarde la plantilla de la ruta en lugar
del path crudo (afecta a todos los servicios: change aparte de `platform`, `etapa1-platform-log-ruta`),
documento descargable y QR del ticket, notificación al comprador, control de
ingreso (estado `USADO`), devoluciones y cancelaciones (Etapa III).

## Capabilities

### New Capabilities
<!-- Ninguna: el detalle pertenece a la capability existente de tickets. -->

### Modified Capabilities
- `sales/tickets`: se agrega el detalle de un ticket por API y su página; "Mis entradas" y la
  página de la compra enlazan cada ticket con su detalle.
- `sales/service-base`: el OpenAPI documenta `POST /api/v1/tickets/consulta`.

## Impact

- **Código:** `services/sales/` en sus capas: error de dominio `TicketNoEncontrado`, lectura de un
  ticket por código (con su dueño) en el puerto y el repositorio SQL de compras, el caso de uso
  `ConsultarTickets.por_codigo`, el router de compras con los DTOs `ConsultaTicketIn` y
  `TicketDetalleOut`, la página nueva y el acceso al detalle desde las páginas existentes.
- **API:** un endpoint nuevo en sales; los existentes no cambian.
- **Datos:** sin migración: la búsqueda usa el `UNIQUE(codigo_ticket)` existente.
- **Otros servicios:** ninguno. Sales solo valida el JWT de identity.
- **Infraestructura:** sin contenedores, puertos ni variables nuevas; se actualizan el README y
  `docs/mockups/sales/`.

## Rollback

- El change solo toca el servicio sales y no tiene migración. Alcanza con revertir el merge de
  `feature/sales/etapa1-sales-tickets`: desaparecen el endpoint, la página y los links, y los
  tickets y el resto de la compra quedan igual.
- En local, volver a levantar desde el commit anterior con `docker compose up --build`.
