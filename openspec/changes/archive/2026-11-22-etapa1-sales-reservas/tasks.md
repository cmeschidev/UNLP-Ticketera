# Tasks

## 1. sales: rama y configuración

- [x] 1.1 Crear la rama `feature/sales/etapa1-sales-reservas` apilada sobre `feature/sales/etapa1-sales-inventario` (decisión del usuario: el inventario todavía no está en `service/sales`; el PR a `service/sales` se abre después de mergear el de inventario) y verificar con `git log` que parte del commit de inventario
- [x] 1.2 Extender `settings.py` con `RESERVA_TTL_MINUTOS` (10), `RESERVA_JOB_INTERVALO_SEGUNDOS` (60) y `RESERVA_MAX_ENTRADAS` (10) y `RESERVA_LOCK_ESPERA_MS` (1000), enteros positivos que fallan nombrando la variable; verificar con tests de defaults y de valores inválidos en `tests/unit/test_settings.py`

## 2. sales: dominio

- [x] 2.1 Implementar los value objects `ClaveIdempotencia`, `EstadoReserva` y `SolicitudDeReserva` (normalización de ítems y `hash_solicitud` SHA-256 canónico, design D1); verificar con tests unitarios de UUID inválido, hash igual con ítems en otro orden y hash distinto con otro asiento, cantidad o evento
- [x] 2.2 Implementar el `ValidadorDeSolicitud` sobre `InventarioDeEvento` (`INVALID_ITEMS`, `TOO_MANY_TICKETS`, `EVENT_NOT_ON_SALE`) y los errores de dominio nuevos con su `code`; verificar con un test unitario por cada escenario de "Validación de la solicitud" y "Solo eventos a la venta" del spec `sales/reservations` (incluido el límite exclusivo de `ventas_hasta`)
- [x] 2.3 Implementar el agregado `Reserva` con `ItemReserva` (`total`, `estado_efectivo(ahora)`, `vencer(ahora)` solo desde `PENDIENTE` vencida) y los eventos `ReservaCreada` / `ReservaVencida` (design D7); verificar con tests unitarios de total `54000.00`, vigente a los 9 minutos, `VENCIDA` en `vence_en` exacto y transiciones inválidas
- [x] 2.4 Definir los puertos `RepositorioReservas`, `LocksRapidos`, `RegistroDeIntentos` y `Outbox`; verificar ampliando el test de que `domain/` no importa Reflex, SQLModel, httpx ni Redis

## 3. sales: infraestructura de datos

- [x] 3.1 Crear los modelos `rx.Model` de `reserva`, `item_reserva`, `intento_reserva` y `outbox` con los `CHECK`, unique, FKs e índices del design D12, agregar la FK de `inventario_asiento.reserva_id` y generar la migración con `reflex db makemigrations` ajustando a mano los `CHECK`, los índices parciales y el `downgrade`; verificar ampliando `tests/integration/test_migrations.py` (tablas creadas, `public` vacío, migración repetida sin cambios, `downgrade -1` que deja las tablas de inventario y `downgrade` hasta inventario que deja solo `log_entry` y `alembic_version`)
- [x] 3.2 Ampliar `tests/integration/test_restricciones.py` para verificar que la base rechaza un estado de reserva desconocido, dos reservas del mismo usuario con la misma clave (y acepta la misma clave en otro usuario), un ítem con cantidad 0, un ítem con asiento y cantidad 2, el mismo asiento dos veces en una reserva y un asiento `RESERVADO` con un `reserva_id` inexistente
- [x] 3.3 Implementar el repositorio SQL de reservas: advisory lock `sales:reserva:<usuario>:<K1>` con `lock_timeout`, búsqueda por `(usuario_id, clave)`, evento `FOR SHARE`, asientos `FOR UPDATE` en orden de id, `UPDATE` condicional de sectores generales en orden de id, inserción de reserva, ítems y outbox, y lectura de una reserva con sus ítems; verificar con tests de integración de cada operación y de que un `lock_timeout` se traduce en `ReservaOcupada` (`RESERVATION_BUSY`)
- [x] 3.4 Implementar `LiberarInventarioDeReserva` y la selección de reservas vencidas (`FOR UPDATE SKIP LOCKED`, lotes de 100), según design D4; verificar con tests de integración de liberación de asientos y cupo, recheck que no vence una reserva vigente y dos transacciones simultáneas que vencen la reserva una sola vez
- [x] 3.5 Implementar el registro de intentos en transacción propia y el outbox SQL con `request_id` del contexto; verificar con tests de integración de que un intento se guarda aunque la transacción comercial haga `ROLLBACK` y de que una falla del registro no lanza excepción

## 4. sales: locks rápidos en Redis

- [x] 4.1 Implementar `LocksRedis` (`SET NX PX 5000` en orden determinístico, asientos y después sectores generales; asiento tomado sin espera; sector con reintentos cada 25 ms hasta `RESERVA_LOCK_ESPERA_MS`; token `sha256(usuario_id:K1)` reentrante para la misma clave, liberación con script Lua que compara el token, `socket_timeout` 0,2 s y fallo abierto si Redis no responde, design D3); verificar con tests de integración contra el Redis del compose: asiento tomado por otro token, mismo token que no se bloquea a sí mismo, sector que se obtiene tras liberarse dentro de la espera, espera agotada que devuelve "sin lock" sin excepción, liberación que no borra un lock ajeno, expiración por TTL y Redis inalcanzable que deja seguir sin excepción

## 5. sales: aplicación

- [x] 5.1 Implementar el caso de uso `ReservarEntradas` según design D1 (sin liberación previa, transacción principal, locks de Redis en `finally`, registro del intento con su resultado y duración); verificar con tests unitarios con fakes para 201, 200 repetida, `IDEMPOTENCY_KEY_REUSED`, `SEATS_NOT_AVAILABLE` con los ids, `INSUFFICIENT_CAPACITY` por pre-chequeo y por `UPDATE` condicional, lock de asiento tomado, espera del lock de sector agotada que continúa y responde 201 o 409 según el cupo, Redis caído, evento no a la venta y reintento con la misma K1 después de un rechazo
- [x] 5.2 Implementar `ConsultarReserva` (dueño o `admin`, estado efectivo) y `VencerReservas` (lotes hasta vaciar); verificar con tests unitarios de dueño, admin, otro cliente, inexistente, `VENCIDA` antes de que corra la tarea y lote lleno que repite
- [x] 5.3 Agregar tests de integración de concurrencia contra PostgreSQL (hilos): 10 clientes por el mismo asiento (uno 201), 10 clientes por los últimos 5 cupos de "Campo" (cinco 201 y cinco 409 `INSUFFICIENT_CAPACITY`, ningún 409 solo por la disputa), 10 clientes por 2 entradas de un "Campo" con 100 disponibles (diez 201 y 80 disponibles), el mismo caso del asiento con Redis caído, 5 reintentos simultáneos con la misma K1 (un 201, cuatro 200, una reserva) y una reserva concurrente con una sincronización que cancela el evento (o se crea antes o responde `EVENT_NOT_ON_SALE`)
- [x] 5.4 Agregar tests de integración de inventario retenido: un asiento y un cupo general de una reserva vencida que la tarea no procesó responden 409 al reservarlos, y después de correr la tarea responden 201 con un único `ReservaVencida` en el outbox

## 6. sales: tarea de vencimiento

- [x] 6.1 Implementar `infrastructure/tareas.py` (`TareaPeriodica` con backoff, mismo patrón que payments) y lanzar `VencerReservas` en el `lifespan` con `RESERVA_JOB_INTERVALO_SEGUNDOS`, deteniéndola al apagar; verificar con tests de que la tarea vence una reserva vencida, sobrevive a una excepción de la base y vuelve a correr, y se detiene con el evento `stop`

## 7. sales: presentación API

- [x] 7.1 Implementar el router `POST /api/v1/reservations` con `require_roles("customer")`, header `Idempotency-Key`, DTOs `ReservaIn`, `ItemIn`, `ReservaOut`, `ItemReservaOut` y `ConflictoReservaOut`, mapeo de errores a 400/404/409/422/503 (`Retry-After`) y `Cache-Control: no-store`, con summary, tags y respuestas de error (design D9); verificar con tests de integración de 201, 200 repetida, 400 sin clave y con clave no UUID, 401, 403 sin `customer` y con token de servicio, 404, cada 409, 422 de negocio y de esquema, y 503 con `lock_timeout` forzado
- [x] 7.2 Implementar `GET /api/v1/reservations/{reservation_id}` (dueño o `admin`); verificar con tests de integración de 200 al dueño y a un `admin`, 404 `RESERVATION_NOT_FOUND` a otro `customer` (idéntico al de una inexistente), 401, 403 con token de servicio, 404 de una inexistente, 422 con id no numérico y estado `VENCIDA` con `vence_en` pasado
- [x] 7.3 Incluir el router en `create_app` y ampliar el test de OpenAPI con los dos endpoints, sus códigos y el header `Idempotency-Key` (spec `sales/service-base`); verificar con `uv run pytest` en `services/sales`
- [x] 7.4 Verificar con tests de integración que una reserva deja un `ReservaCreada` en `outbox` (sin `publicado_en`), un rechazo y un reintento no agregan eventos, y cada solicitud autenticada deja su `intento_reserva` (`EXITO`, `REPETIDA`, `RECHAZADO`) sin datos sensibles en `detalle_error`

## 8. sales: presentación UI y mockups

- [x] 8.1 Crear los mockups `docs/mockups/sales/evento-seleccion.svg` y `docs/mockups/sales/reserva.svg` y agregar `/reservas/{reserva_id}` a `docs/mockups/sales/README.md`, con el formato de los existentes; verificar que los SVG abren en el navegador
- [x] 8.2 Agregar a `/eventos/[evento_id]` la selección de asientos `DISPONIBLE` y de cantidades generales (tope en disponibles), el total, el botón "Reservar" con la K1 reutilizada mientras la selección no cambia, el login con `next` sin sesión, el aviso sin rol `customer` y el manejo de 409 que quita solo los asientos tomados y recarga el plano (design D10); verificar con tests de página para evento a la venta con selección, evento no a la venta sin controles, doble clic con una sola reserva, redirección al login y asiento tomado por otro
- [x] 8.3 Implementar la página `/reservas/[reserva_id]` con sesión, ítems, total, estado, cuenta regresiva hasta `vence_en`, botón "Pagar" deshabilitado con "Pago disponible próximamente", estado "Vencida" con link al evento y "Reserva no encontrada" para ajenas, inexistentes o ids no numéricos; verificar con tests de página para cada escenario de "Página de la reserva" del spec `sales/reservations`

## 9. platform/compose y documentación del servicio

- [x] 9.1 Agregar `RESERVA_TTL_MINUTOS`, `RESERVA_JOB_INTERVALO_SEGUNDOS`, `RESERVA_MAX_ENTRADAS` y `RESERVA_LOCK_ESPERA_MS` al servicio `sales` de `docker-compose.yml` con `${VAR:-default}` y documentarlas en `.env.example`; verificar con `docker compose config` sin `.env`
- [x] 9.2 Actualizar el README ("Cómo levantar y verificar": reservar desde `http://localhost:3003/eventos/900001` con `cliente@ticketera.local`, ver `/reservas/{id}`, comprobar los asientos `RESERVADO` en la disponibilidad, `curl` de `POST /api/v1/reservations` con `Idempotency-Key` y cómo ver el vencimiento con `RESERVA_TTL_MINUTOS=1`) y `services/sales/README.md` (endpoints, variables, tarea de vencimiento, outbox sin publicar); verificar ejecutando los comandos tal como están escritos

## 10. Verificación integral

- [x] 10.1 Desde un clon limpio de la rama, solo con Docker y sin `.env`, ejecutar `docker compose up --build --wait` y verificar que todos los contenedores quedan `healthy`; que con `cliente@ticketera.local` / `demo1234` se reservan A1 y 2 entradas de "Campo" en `http://localhost:3003/eventos/900001` y la página pasa a `/reservas/{id}` con el total y la cuenta regresiva; que la disponibilidad informa A1 `RESERVADO` y "Campo" con 198; que el `curl` del README repetido con la misma `Idempotency-Key` responde 200 con la misma reserva y con otra selección 409 `IDEMPOTENCY_KEY_REUSED`; que sin token responde 401; que `/docs` muestra los endpoints nuevos; y que con `RESERVA_TTL_MINUTOS=1` la reserva se ve `VENCIDA` al minuto mientras A1 sigue `RESERVADO`, y A1 vuelve a `DISPONIBLE` cuando corre la tarea (a lo sumo 60 s después); terminar con `docker compose down -v`
- [x] 10.2 Ejecutar `uv run pytest` en `services/sales` (unit e integration) y `openspec validate --specs --strict`, y verificar que todo pasa

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` (fecha, nombre, Etapa I, resumen, decisiones D2–D4, D6 y D12, con los desvíos del modelo de datos de D3, D4 y D6, problemas encontrados).
- Archivar el change en la rama `feature/sales/etapa1-sales-reservas` y abrir el PR contra `service/sales`.
- Siguiente change de sales: checkout con payments, órdenes y tickets (`PROCESANDO_PAGO`), reutilizando `LiberarInventarioDeReserva` para el pago vencido.
