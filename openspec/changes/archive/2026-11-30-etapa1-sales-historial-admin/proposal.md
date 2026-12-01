# Proposal

## Why

La spec `.scratch/admin-sin-customer/` decide que un usuario no puede ser `admin` y `customer` a la
vez. Identity lo hará cumplir: asignar `admin` va a quitar `customer` (issue 02). Un usuario que
compró entradas y después pasa a ser admin tiene que poder seguir viéndolas como historial, aunque ya
no pueda comprar (decisión D4). Hoy `GET /api/v1/tickets` exige `customer`, así que ese admin
recibiría 403. Este change va primero en el orden de merge, para que cuando lleguen los cambios de
identity y del menú (issues 02 y 03) el admin no pierda el acceso a lo que compró.

Etapa I de `docs/requerimientos.pdf`: compra de tickets y autenticación con los tres tipos de
usuario. Los clientes compran tickets y los administradores hacen gestión, mantenimiento y tareas
operativas. Este change deja la consulta de las entradas propias disponible para los dos, y la
compra solo para el cliente.

## What Changes

- `GET /api/v1/tickets` (mis entradas) acepta un usuario con `customer` o con `admin`. Sigue
  devolviendo solo los tickets del usuario autenticado. Un usuario sin ninguno de los dos roles, o un
  token de servicio, sigue recibiendo 403.
- Reservar y pagar exigen `customer` y, además, que el usuario no tenga `admin`. Hoy el admin
  inicial tiene los dos roles y sales lo dejaba comprar. Sales aplica la regla D1 sin esperar a
  identity: un token con `admin` recibe 403 al reservar y al pagar por la API, y en las páginas
  ("Reservar" en el evento y "Pagar" en la reserva) ve "Tu usuario no puede comprar entradas."
- La página `/mis-entradas` muestra "Todavía no tenés entradas" con el link al catálogo solo si el
  usuario puede comprar (`customer` sin `admin`). A un admin le muestra el mensaje sin link.
- Se actualizan la descripción OpenAPI de `GET /api/v1/tickets` y el README (paso de mis entradas, con
  la verificación para el admin).

Fuera de este change: la regla en identity (issue 02, `etapa1-identity-admin-sin-customer`), "Mis
entradas" en el menú para el admin (issue 03, platform) y quitar "Mis entradas" del header de sales
(issue 02 de `.scratch/sales-menu-usuario/`).

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/tickets`:
  - "Mis entradas por la API" pasa a aceptar `customer` o `admin`.
  - "Página de mis entradas" muestra el link de compra solo a quien puede comprar.
- `sales/reservations`: "Crear una reserva", "Reserva desde la página del evento" y "Página de la
  reserva" rechazan a un usuario con `admin`.
- `sales/checkout`: "Iniciar el pago de una reserva" rechaza a un usuario con `admin`.

## Impact

- Código de sales:
  - `services/sales/sales/presentation/api/compras.py`: autorización y descripción de `mis_tickets`.
  - `services/sales/sales/presentation/roles.py` (nuevo): `puede_comprar(roles)` y la dependencia
    `require_comprador`.
  - `presentation/api/reservas.py` y `compras.py`: reservar y pagar usan `require_comprador`.
  - `presentation/pages/evento.py`, `reserva.py` y `mis_entradas.py`: usan `puede_comprar`.
- Tests de sales:
  - `tests/integration/test_api_compras.py`: mis tickets con admin, y reserva y checkout con admin.
  - `tests/unit/test_pages.py` o un test nuevo de la página de mis entradas.
  - `tests/unit/test_api.py`: la descripción OpenAPI.
- Documentación: README, paso 13 (compra completa) o 14 (detalle de una entrada).
- Contratos: `GET /api/v1/tickets` amplía quién puede llamarlo. `POST /api/v1/reservations` y el
  checkout dejan de aceptar a un usuario con `admin`. Es una restricción de autorización (403), no
  un cambio en la forma de la API, así que no cambia la versión. Ningún cliente de la plataforma
  compra con un usuario admin.
- Sin cambios en el dominio, los casos de uso, la base, las migraciones, los eventos, las llamadas a
  otros servicios ni `docker-compose.yml`.

## Rollback

Revertir el commit del change en `feature/sales/etapa1-sales-historial-admin` (o el merge en
`service/sales`) y reconstruir la imagen de sales. No hay datos ni migraciones que deshacer. Si
identity ya hubiera quitado `customer` a los admins, al revertir los admins vuelven a recibir 403 en
mis entradas hasta que se revierta también el change de identity.
