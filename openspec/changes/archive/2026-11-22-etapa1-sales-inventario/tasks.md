# Tasks

## 1. sales: dependencias y configuración

- [x] 1.1 Crear la rama `feature/sales/etapa1-sales-inventario` desde `service/sales`, agregar `httpx`, `tenacity` y `pybreaker` a sales con `uv add` y verificar que `uv sync --locked` pasa y la imagen de sales construye
- [x] 1.2 Extender `settings.py` con `CATALOG_API_URL`, `CATALOG_TIMEOUT_SECONDS`, `SALES_DEMO_SEED` y `SALES_DEMO_OWNER_ID` (defaults del design D17, validación que falla nombrando la variable) y cargar `load_service_client_config` en el `Container`; verificar con tests unitarios de defaults y de valores inválidos en `tests/unit/test_settings.py`

## 2. sales: dominio

- [x] 2.1 Implementar los value objects `Precio`, `VentanaDeVentas`, `EstadoVenta` (con el mapeo desde el estado de catalog), `TipoSector` y `EstadoAsiento`; verificar con tests unitarios de redondeo a 2 decimales, límites `[desde, hasta)` y mapeo `publicado`/`suspendido`/`cancelado`/desconocido
- [x] 2.2 Implementar `ConfiguracionDeVenta` con sus validaciones de contrato (fechas, capacidad y precio ≥ 0, tipo, ids repetidos, numerado con capacidad = asientos); verificar con un test unitario por cada caso inválido del spec `inventory-sync` ("Configuración inválida de catalog")
- [x] 2.3 Implementar el agregado `InventarioDeEvento` (disponibles por sector, `a_la_venta` según el reloj) y el `ConciliadorDeInventario` (`creado`, `actualizado`, `sin_cambios`, `ConfiguracionInmutable`); verificar con tests unitarios de evento nuevo, reprogramación, cancelación, notificación sin cambios, precio cambiado y sector nuevo
- [x] 2.4 Definir los puertos `CatalogoDeEventos`, `RepositorioInventario` y `Reloj` y los errores de dominio (`EventoNoEncontrado`, `CatalogoNoDisponible`, `CatalogoRechazo`, `ConfiguracionInvalida`); verificar con un test que `domain/` no importa Reflex, SQLModel, httpx ni Redis

## 3. sales: infraestructura de datos

- [x] 3.1 Crear los modelos `rx.Model` de `estado_venta_evento`, `inventario_sector` e `inventario_asiento` en el schema `sales` con los `CHECK`, unique e índices del design D12 (`reserva_id` sin FK), registrarlos en `infrastructure/models.py` y generar la migración con `reflex db makemigrations`, ajustando a mano los `CHECK`, los índices parciales y el `downgrade`; verificar ampliando `tests/integration/test_migrations.py` (tablas creadas, `public` vacío, migración repetida sin cambios, `downgrade` que deja solo `log_entry` y `alembic_version`)
- [x] 3.2 Agregar tests de integración contra PostgreSQL que verifiquen que la base rechaza la sobreventa de un sector, valores negativos, un asiento duplicado, un asiento `RESERVADO` sin reserva/vencimiento (y con ellos en otro estado) y fechas incoherentes
- [x] 3.3 Implementar `RepositorioInventarioSql`: advisory lock transaccional con prefijo `sales:inventario:` y `lock_timeout`, carga del inventario de un evento, inserciones con `ON CONFLICT DO NOTHING`, actualización de estado y fechas con `actualizado_en`, y lectura de disponibilidad en `REPEATABLE READ` con asientos ordenados por fila y número; verificar con tests de integración de cada operación y de que dos transacciones del mismo evento se serializan mientras las de eventos distintos no

## 4. sales: cliente de catalog

- [x] 4.1 Implementar `infrastructure/catalog_client.py` según el contrato supuesto del design D14 (`sales-configuration` y asientos paginados siguiendo `total`), con `httpx.Client`, `ServiceAuth` del cliente `sales`, timeout y propagación de `X-Request-ID`, mapeando 404 a `EventoNoEncontrado`, otros 4xx a `CatalogoRechazo` y la respuesta a `ConfiguracionDeVenta`; verificar con tests de contrato con `httpx.MockTransport` y respuestas grabadas (3 páginas de asientos, campos faltantes, 404, 403)
- [x] 4.2 Envolver el cliente con `tenacity` (3 intentos, backoff exponencial, solo timeout/conexión/5xx) y `pybreaker` con `CircuitRedisStorage` `sales:breaker:catalog` y fail-open a memoria, y mapear `ServiceTokenUnavailable` a `CatalogoNoDisponible`; verificar con tests de 503 transitorio que se recupera, timeout, apertura del circuito tras 5 fallas sin llamar a catalog, 4xx sin contar y Redis caído al crear el breaker

## 5. sales: aplicación

- [x] 5.1 Implementar el caso de uso `SincronizarInventario` (lock por evento → consulta completa a catalog → validación → conciliación → escritura o `ROLLBACK`); verificar con tests unitarios con fakes de catalog y repositorio para `creado`, `sin_cambios`, `actualizado`, inmutable, inválido, 404, catalog caído con evento nuevo y conocido, y falla en la segunda página de asientos sin escritura
- [x] 5.2 Implementar el caso de uso `ConsultarDisponibilidad` (evento, sectores, disponibles, asientos, `a_la_venta` con el reloj); verificar con tests unitarios de sectores con reservados y vendidos, venta no iniciada, límite exclusivo de `ventas_hasta`, evento cancelado y evento inexistente
- [x] 5.3 Implementar `SembrarEventoDemo` según el design D11 (bajo el mismo advisory lock, solo inserta si no existe, pasa por `ConfiguracionDeVenta`); verificar con tests de integración de primer arranque, reinicio sin cambios, dos ejecuciones concurrentes con un solo juego de filas y `SALES_DEMO_SEED=false`

## 6. sales: presentación API

- [x] 6.1 Implementar el router `PUT /api/v1/events/{event_id}/inventory` con `require_service("sales:inventario")`, DTOs `SincronizacionOut` y `ErrorOut` en `presentation/api/schemas.py`, mapeo de errores a 404/409/502/503 (con `Retry-After`) y summary, tags y respuestas de error en el OpenAPI; verificar con tests de integración de 200 (`creado` y `sin_cambios`), 401, 403 con token de usuario `admin`, 403 con servicio sin rol, 422 con id no numérico, 409, 502 (`CATALOG_INVALID_CONFIGURATION` y `CATALOG_REJECTED`) y 503 con catalog simulado caído
- [x] 6.2 Agregar un test de integración de concurrencia: 5 notificaciones simultáneas del mismo evento nuevo responden 200 (una `creado`, cuatro `sin_cambios`) y dejan una sola fila por sector y asiento; y una reprogramación notificada durante una sincronización en curso deja guardada la fecha nueva
- [x] 6.3 Implementar el router `GET /api/v1/events/{event_id}/availability`, público, con `DisponibilidadOut`/`SectorOut`/`AsientoOut`, precio como string decimal y `Cache-Control: no-store`; verificar con tests de integración de 200 sin token, asientos ordenados, 404 `EVENT_NOT_FOUND`, 422, cabecera de caché y una consulta durante una sincronización que nunca devuelve el evento a medias
- [x] 6.4 Incluir los routers en `create_app`, lanzar `SembrarEventoDemo` en el `lifespan` y ampliar el test de OpenAPI con los dos endpoints y sus códigos (spec `sales/service-base`); verificar con `uv run pytest` en `services/sales`

## 7. sales: presentación UI y mockup

- [x] 7.1 Crear el mockup `docs/mockups/sales/evento-disponibilidad.svg` (evento a la venta con plano numerado y sector general, leyenda de estados y aviso de estado) y `docs/mockups/sales/README.md` con la tabla de rutas, con el mismo formato que `docs/mockups/payments/`; verificar que el SVG abre en el navegador
- [x] 7.2 Implementar la página pública `/eventos/[evento_id]` con `EventoDisponibilidadState.on_load` llamando a `ConsultarDisponibilidad`, plano por fila con símbolo y texto por estado, sectores generales con "N disponibles de M", avisos por estado y "Evento no encontrado", sin controles de reserva, según el mockup; verificar con tests de página en `tests/unit/test_pages.py` para evento a la venta, cancelado, inexistente, id no numérico, ausencia de acción de reserva y que no redirige sin sesión

## 8. platform/compose y documentación del servicio

- [x] 8.1 Actualizar `docker-compose.yml`: en `identity`, `SERVICE_CLIENTS` con `catalog`, `SERVICE_CLIENT_CATALOG_SECRET`, `SERVICE_CLIENT_CATALOG_ROLES=sales:inventario` y `SERVICE_CLIENT_SALES_ROLES=payments:client,catalog:reader`; en `sales`, `CATALOG_API_URL`, `CATALOG_TIMEOUT_SECONDS`, `SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET`, `SALES_DEMO_SEED` y `SALES_DEMO_OWNER_ID`, todas con default; documentarlas en `.env.example`; verificar con `docker compose config` sin `.env` y que identity arranca con el cliente `catalog` activo
- [x] 8.2 Actualizar el README ("Cómo levantar y verificar": URL de la página del evento demo, `curl` de disponibilidad, cliente `catalog` y rol nuevo de `sales` en la tabla de clientes de servicio) y `services/sales/README.md` (endpoints, variables y el desvío HTTP de la Etapa I); verificar ejecutando los comandos tal como están escritos

## 9. Verificación integral

- [x] 9.1 Desde un clon limpio de la rama, solo con Docker y sin `.env`, ejecutar `docker compose up --build --wait` y verificar que todos los contenedores quedan `healthy`, que `http://localhost:3003/eventos/900001` muestra "Platea" (50 asientos) y "Campo" (200 disponibles), que `curl http://localhost:8003/api/v1/events/900001/availability` responde 200 con `Cache-Control: no-store`, que `PUT /api/v1/events/900001/inventory` sin token responde 401 y con un token del cliente `catalog` obtenido de identity responde 404 `EVENT_NOT_FOUND` mientras catalog no expone el contrato (sin cambiar el evento demo), que con `docker compose stop catalog` responde 503 `CATALOG_UNAVAILABLE`, que `/docs` muestra los endpoints nuevos, y que después de `docker compose restart sales` el evento demo no cambió; terminar con `docker compose down -v`
- [x] 9.2 Ejecutar `uv run pytest` en `services/sales` (unit e integration) y `openspec validate --specs --strict`, y verificar que todo pasa

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` (fecha, nombre, Etapa I, resumen, decisiones D2–D5 y el desvío HTTP, problemas encontrados).
- Archivar el change en la rama `feature/sales/etapa1-sales-inventario` y abrir el PR contra `service/sales`.
- Coordinar con el change de catalog la implementación del contrato supuesto (design D14) y el envío de la notificación.
