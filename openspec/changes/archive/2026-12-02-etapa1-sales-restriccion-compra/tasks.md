# Tasks

## 1. sales: presentación

- [x] 1.1 `puede_comprar` excluye también `event_owner`, y `require_comprador` responde 403 con "Tu usuario no puede comprar entradas" y el log `auth_no_compra`; tests unitarios de la regla
- [x] 1.2 Tests de la API: reservar y pagar con `event_owner` (con y sin `customer`) dan 403 y no cambian nada
- [x] 1.3 Tests de páginas: "Reservar" y "Pagar" muestran el mensaje a un owner, y `/mis-entradas` no le muestra el link al catálogo

## 2. Documentación

- [x] 2.1 Actualizar el recorrido del README y `services/sales/README.md`, y sumar la entrada del change a `docs/bitacora.md`

## 3. Verificación

- [x] 3.1 ruff, `openspec validate --strict` y tests de sales (unitarios e integración)
- [x] 3.2 Desde una copia limpia y solo con Docker, `docker compose up --build`; en el navegador, `owner@ticketera.local` no puede reservar ni pagar y un cliente sí
