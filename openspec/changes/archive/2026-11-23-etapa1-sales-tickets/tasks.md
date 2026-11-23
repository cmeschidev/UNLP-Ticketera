# Tasks

## 1. sales: rama

- [x] 1.1 Actualizar `service/sales` desde `origin` y comprobar que ya tiene mergeados los PRs de inventario, reservas y checkout (`git log service/sales` contiene `d418718`, o los merges equivalentes). Si están, crear la rama `feature/sales/etapa1-sales-tickets` desde `service/sales`, según el flujo de ramas del proyecto. Si alguno falta, crearla apilada sobre `feature/sales/etapa1-sales-checkout`, registrar en la bitácora que la rama quedó apilada y abrir su PR recién después de mergear el del checkout. Verificar con `git log` de qué commit parte la rama

## 2. sales: dominio y aplicación

- [x] 2.1 Agregar el error `TicketNoEncontrado` (`TICKET_NOT_FOUND`), sumar `usuario_id` y `evento_finaliza_en` (con valores por defecto) a `TicketVista` y `ticket_por_codigo` al puerto `LecturaDeCompras` (design D1); verificar con el test de código del error y el de pureza del dominio
- [x] 2.2 Implementar `ConsultarTickets.por_codigo(codigo, usuario_id, es_admin)` (design D2: dueño o `admin`, `TicketNoEncontrado` sin el código en el mensaje para lo ajeno o inexistente); verificar con tests unitarios con fakes para el dueño, un `admin`, otro cliente y un código inexistente, comprobando que los dos últimos lanzan el mismo error con el mismo mensaje

## 3. sales: infraestructura

- [x] 3.1 Implementar `SqlLecturaCompras.ticket_por_codigo` sobre `_select_tickets()` y poblar `usuario_id` y `evento_finaliza_en` en `_ticket` (design D1); verificar con tests de integración de un ticket numerado (fila, número, sector, evento, inicio y fin), uno general (asiento nulo), un código inexistente (`None`) y de que `tickets_de_orden` y `tickets_de_usuario` siguen devolviendo lo mismo

## 4. sales: presentación API

- [x] 4.1 Implementar `POST /api/v1/tickets/consulta` en el router de compras (`current_user`, cuerpo `ConsultaTicketIn {codigo_ticket: UUID}`, `TicketDetalleOut`, 404 `TICKET_NOT_FOUND` sin el código en el detalle, `Cache-Control: no-store`, summary "consulta sin efectos", tag `tickets` y respuestas de error, design D3); verificar con tests de integración de 200 al dueño (numerado y general), 200 a un `admin`, 404 a otro `customer` idéntico al de un código inexistente, 422 con `{"codigo_ticket": "abc"}` y sin cuerpo, 401 sin token, 403 con token de servicio, ausencia del id interno y del `usuario_id`, consultas repetidas iguales, y de que `GET /api/v1/tickets` sigue respondiendo la lista
- [x] 4.2 Verificar con un test de integración que la bitácora de solicitudes (salida del logger del `RequestLogMiddleware`) registra la consulta exitosa y la rechazada con el path `/api/v1/tickets/consulta`, el `user_id` y sin el código en ningún campo (design D4)
- [x] 4.3 Ampliar el test de OpenAPI con `POST /api/v1/tickets/consulta` (200 con `TicketDetalleOut`, 401, 403, 404 y 422, cuerpo `ConsultaTicketIn` con `codigo_ticket` en formato `uuid`), según el delta de `sales/service-base`; verificar con `uv run pytest tests/unit/test_api.py`

## 5. sales: presentación UI y mockups

- [x] 5.1 Crear el mockup `docs/mockups/sales/entrada.svg` (detalle de una entrada numerada y la variante "Entrada no encontrada") con el formato de `compra.svg`, y agregar `/entradas` a `docs/mockups/sales/README.md`; verificar que el SVG es XML válido y abre en el navegador
- [x] 5.2 Implementar la página `/entradas` sin el código en la URL (`EntradaState.codigo` en el estado de la sesión, evento `abrir(codigo)` que redirige a `/entradas`, `on_load` que va a `/mis-entradas` sin código, estados `ok` / `no_encontrada` / `no_disponible`, badge con texto, links "Ver la compra" y "Mis entradas") y registrarla en `sales.py` (design D5); verificar con tests de página para cada escenario de "Página del detalle de un ticket" (entrada numerada, general, ajena o inexistente, sin entrada elegida, sin sesión y base no disponible), incluido que la URL de destino de `abrir` es `/entradas` sin el código
- [x] 5.3 Dar acceso al detalle desde cada ticket de `/mis-entradas` y de `/compra/[orden_id]` con `on_click=EntradaState.abrir(codigo)`; verificar con tests de página que el render contiene el acceso al detalle de cada ticket, que ninguna URL generada incluye el código y que los escenarios existentes de esas páginas siguen pasando

## 6. Documentación del servicio

- [x] 6.1 Actualizar el README ("Cómo levantar y verificar": elegir una entrada en `/mis-entradas`, su detalle en `/entradas` y el `curl` de `POST /api/v1/tickets/consulta` con y sin token) y `services/sales/README.md` (endpoint nuevo, por qué es POST y la página); verificar ejecutando los comandos tal como están escritos

## 7. Verificación integral

- [x] 7.1 Desde un clon limpio de la rama, solo con Docker y sin `.env`, ejecutar `docker compose up --build --wait` y verificar que todos los contenedores quedan `healthy`; que después de la compra demo (A1 y 3 de "Campo" con `cliente@ticketera.local` y Mercado Pago simulado), desde `/mis-entradas` y `/compra/{id}` se abre cada entrada en `/entradas` sin el código en la URL, que el detalle muestra el evento, el lugar, el estado y el código, que abrir `/entradas` directamente vuelve a "Mis entradas", que el `curl` del README responde 200 con el token del cliente, 404 con un UUID inexistente o de otro usuario y 401 sin token, que `logs/sales.log` no contiene el código consultado, y que `/docs` muestra el endpoint nuevo; terminar con `docker compose down -v`
- [x] 7.2 Ejecutar `uv run pytest` en `services/sales` (unit e integration) y `openspec validate --specs --strict`, y verificar que todo pasa

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` (fecha, nombre, Etapa I, resumen, decisiones D1–D3, problemas encontrados).
- Archivar el change en la rama `feature/sales/etapa1-sales-tickets` y abrir el PR contra `service/sales` (si la rama quedó apilada, después de mergear el del checkout).
