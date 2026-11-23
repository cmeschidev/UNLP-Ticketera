# Design

## Context

Ver proposal.md (Why). Estado actual en `services/sales/`:

- `SincronizarInventario` (application) toma el advisory lock del evento, pide la configuración al
  puerto `CatalogoDeEventos.obtener_configuracion(evento_id)`, concilia con
  `ConciliadorDeInventario` (crear, actualizar estado y fechas, o `ConfiguracionInmutable`) y
  escribe en una transacción. La usa solo `PUT /api/v1/events/{event_id}/inventory`.
- `CatalogoHttp` + `CatalogoResiliente` (infrastructure) implementan el puerto contra
  `sales-configuration`, con token de servicio, reintentos (tenacity) y circuit breaker en Redis
  (`sales:breaker:catalog`).
- El `lifespan` siembra el evento demo (`SembrarEventoDemo`, `SALES_DEMO_SEED`) y corre dos
  `TareaPeriodica` (vencimiento de reservas y consulta de pagos), que reintentan con backoff.
- Catalog expone `GET /api/v1/events?page=&size=` (público, `size` ≤ 100) con `PaginaEventos`:
  `items[]` (`id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`,
  `precio_desde`, `sectores[]` con `id`, `nombre`, `es_numerado`, `capacidad`, `precio`), `page`,
  `size`, `total`. No trae `owner_id`, fin del evento, fin de la venta, estado ni asientos.

Bounded contexts: sales (consumidor) y catalog (proveedor, sin cambios). Agregado afectado:
`InventarioDeEvento` (estado de venta, sectores y asientos). No se agregan eventos de dominio.

## Goals / Non-Goals

**Goals:**
- Vender los eventos publicados en catalog sin cambios en catalog.
- Reutilizar la sincronización por evento existente (lock, conciliación, transacción).
- Que una falla de catalog nunca borre ni suspenda eventos por error.

**Non-Goals:**
- Aplicar cambios comerciales (capacidad, precio, sectores) en eventos ya sincronizados.
- Estados `CANCELADO`/`SUSPENDIDO` informados por catalog y devoluciones (Etapa 3 / Etapa III).
- Exponer en sales un listado propio de eventos: la navegación al evento llega desde catalog.

## Decisions

### D1. Cliente del listado (`CatalogoListado`) en lugar de `sales-configuration`
`infrastructure/catalog_client.py` pasa a leer `GET /api/v1/events?page=N&size=100` hasta cubrir
`total` (con un tope de páginas), sin `Authorization`. Devuelve un `ListadoDeCatalog(eventos,
completo)`: `completo` es verdadero solo si se leyeron todas las páginas. Mantiene la clasificación
de errores actual (timeout/5xx → `CatalogoNoDisponible`, otro 4xx → `CatalogoRechazo`, cuerpo fuera
de contrato → `ConfiguracionInvalida`) y la resiliencia (`CatalogoResiliente` generalizado para
envolver cualquier llamada idempotente). Se borra el código de `sales-configuration` y de asientos
paginados. Alternativa descartada: conservar los dos clientes; no hay quien implemente el viejo.

Sin token: el listado es público, y no depender de identity evita que una caída de identity frene
la sincronización.

### D2. Mapeo con datos provisorios, en el dominio
`domain/listado.py` (puro, sin I/O) convierte cada evento del listado en `ConfiguracionDeVenta`
con `ParametrosProvisorios(duracion, owner_id)`:

| Dato | Regla |
|---|---|
| `inicia_en` | `fecha_inicio` + `hora_inicio` con offset fijo UTC−3 (Argentina no usa horario de verano; evita depender de `tzdata` en la imagen) |
| `finaliza_en` | `inicia_en` + `SALES_DURACION_EVENTO_HORAS` |
| ventana | `[inicio_venta, inicia_en)` |
| estado | `HABILITADO` (el listado solo trae publicados) |
| owner | `SALES_OWNER_PROVISORIO_ID` |
| tipo | `es_numerado` → `NUMERADO`, si no `GENERAL` |
| asientos | capacidad C → filas `A`, `B`, … `Z`, `AA`, `AB`… de 10 (la última con el resto), números 1..10 |
| id de asiento | `uuid5(NAMESPACE_SALES, f"{sector_id}:{fila}:{numero}")` (36 caracteres, estable y único entre sectores) |

Un evento que no cumple (campos faltantes, venta que empieza después del inicio, ids inválidos)
lanza `ConfiguracionInvalida`, como hoy. Alternativa descartada para el id de asiento:
`f"{sector_id}-{fila}{numero}"`, que supera 36 caracteres cuando el sector es un UUID.

### D3. Caso de uso `SincronizarCatalogo` (ciclo periódico)
```
TareaPeriodica("sincronizacion_catalog", cada CATALOG_SYNC_INTERVALO_SEGUNDOS)
  |
  v
SincronizarCatalogo.ejecutar()
  listado = catalogo.listar()                 -- CatalogoNoDisponible: el ciclo falla y
  |                                              TareaPeriodica reintenta con backoff
  for cada evento del listado:
  |   try  config = configuracion_desde_listado(evento, provisorios)
  |        SincronizarInventario.ejecutar(id, fuente=config)   -- lock + conciliar + escribir
  |   except ConfiguracionInvalida | ConfiguracionInmutable:
  |        log.warning y seguir con el próximo
  if listado.completo:
      for id in eventos HABILITADO de sales que no están en el listado:
          SuspenderEvento(id)                  -- bajo el mismo advisory lock del evento
  return cantidad de eventos creados/actualizados/suspendidos
```
`SincronizarInventario` recibe la configuración ya armada a través de una fuente en memoria que
implementa el puerto (`FuenteFija(config)`), así conserva el orden lock → consulta → escritura y
sus tests. Un evento local `CANCELADO` no se reactiva: el caso de uso mantiene su estado aunque
esté en el listado.

### D4. `PUT .../inventory` como "sincronizá ya"
El endpoint conserva ruta, rol (`sales:inventario`), respuestas y códigos. Implementa el puerto
`obtener_configuracion(evento_id)` sobre el listado: lo recorre, toma el evento pedido y lo mapea;
si el listado completo no lo tiene, `EventoNoEncontrado` (404). Ya no pide token de servicio para
llamar a catalog, así que desaparece el 503 por falta de token propio.

### D5. Suspensión de eventos despublicados
`SuspenderEvento` toma el lock del evento, relee su estado y, si es `HABILITADO`, lo pasa a
`SUSPENDIDO` (repositorio: `suspender(evento_id, ahora)`). Solo se ejecuta con `listado.completo`,
para que una página fallida no suspenda eventos. Las reservas toman el evento `FOR SHARE`: una
suspensión espera a que terminen las reservas en curso, igual que la cancelación hoy.

### D6. Se quita el evento demo
Se borran `domain/demo.py`, `SembrarEventoDemo`, `sembrar_demo` del `lifespan`, `demo_seed` y
`demo_owner_id` de los settings y `SALES_DEMO_SEED`/`SALES_DEMO_OWNER_ID` del compose y de
`.env.example`. No hay migración de datos: el evento `900001` de una base existente no está en el
listado y queda `SUSPENDIDO` por D5, con sus compras visibles. "Mis entradas" sin tickets enlaza al
catálogo (`CATALOG_UI_URL` + `/events`) en lugar del evento demo.

### D7. Settings nuevos
`CATALOG_SYNC_INTERVALO_SEGUNDOS` (60), `SALES_DURACION_EVENTO_HORAS` (3, entero > 0),
`SALES_OWNER_PROVISORIO_ID` (texto de 1 a 64, por defecto `00000000-0000-4000-8000-000000000001`,
el owner del evento demo) y `CATALOG_UI_URL` (`http://localhost:3002`), con defaults en el compose.

## Contratos con otros servicios

- **Catalog → sales (sync HTTP, nuevo uso):** `GET /api/v1/events?page=N&size=100`, sin token.
  Falla: el ciclo no cambia nada y se reintenta con backoff (1 s a 60 s); la notificación responde
  503 `CATALOG_UNAVAILABLE` con `Retry-After`. Circuito abierto tras 5 fallas, compartido entre
  réplicas por Redis. Un 4xx → `CatalogoRechazo` (502 en la notificación, aviso en el ciclo).
- **Sales → payments:** sin cambios de contrato; el `owner_id` es el provisorio.
- **Catalog → sales (`PUT .../inventory`):** mismo contrato; catalog todavía no lo llama.

## Endpoints

| Método y ruta | Rol | Request / response | Errores |
|---|---|---|---|
| `PUT /api/v1/events/{event_id}/inventory` | servicio con `sales:inventario` | sin cuerpo / `SincronizacionOut` (sin cambios) | 401, 403, 404 `EVENT_NOT_FOUND`, 409 `IMMUTABLE_CONFIGURATION`, 422, 502 `CATALOG_INVALID_CONFIGURATION`/`CATALOG_REJECTED`, 503 `CATALOG_UNAVAILABLE` |

`GET .../availability`, reservas, checkout y tickets no cambian.

## Concurrencia e idempotencia

Cada evento se sincroniza bajo su advisory lock (`pg_advisory_xact_lock` sobre
`sales:inventario:<evento_id>`), igual que hoy: un ciclo, una notificación y otra réplica se
serializan por evento y no por ciclo. La sincronización es idempotente (mismo listado →
`sin_cambios`; ids de asiento deterministas). La suspensión relee el estado bajo el lock.

## Cache

No se agrega cache. El listado se lee en cada ciclo; el resultado vive en la base de sales.

## docker-compose

Sin contenedores ni puertos nuevos. Sales agrega las variables de D7 y quita las del demo. No se
agrega `depends_on: catalog`: si catalog no está listo, la tarea reintenta sola. Los datos demo
pasan a ser los eventos de catalog (`e-1`, `e-2`, `e-3`); el README los usa.

## Risks / Trade-offs

- [Owner provisorio: payments liquida todo a un mismo owner] → Documentado; issue 02 de catalog.
  Agregar a ese issue que el listado no expone `owner_id`.
- [Asientos generados no coinciden con el plano real del lugar] → Provisorio (issue 06); cuando
  catalog publique asientos, la Etapa 3 migra los ids de los ya vendidos.
- [Un cambio comercial en catalog nunca llega a sales] → Aviso en cada ciclo; regla de catalog
  pendiente (issue 09).
- [Listado grande: recorrerlo cada 60 s] → Hoy 3 eventos; `size=100` y tope de páginas. La consulta
  por id (issue 03) lo resuelve en la Etapa 3.
- [Hora local como UTC−3 fijo] → Correcta para Argentina; el contrato definitivo debería traer
  fechas con zona.

## Migration Plan

1. Deploy de sales: el primer ciclo crea los eventos de catalog y suspende el demo.
2. Verificar en el stack: `GET /api/v1/events/e-1/availability` con sus sectores y 100 asientos
   generados; compra completa de `e-1`; `900001` `SUSPENDIDO` con sus tickets visibles.
3. Rollback: ver proposal.md.
