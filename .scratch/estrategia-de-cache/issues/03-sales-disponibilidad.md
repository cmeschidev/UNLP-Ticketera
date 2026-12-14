# Disponibilidad de un evento con write-through

Status: done

Ver [la spec](../spec.md) y [ADR-0003](../../../docs/adr/0003-estrategia-de-cache.md).

## Qué se pide

- `ConsultarDisponibilidad` lee primero de Redis (`sales:cache:disponibilidad:<evento>`). Si no está,
  recalcula desde la base y la guarda con un TTL de 5 s.
- La copia guarda el **inventario** (lugares libres, fechas de venta y estado), no el resultado de
  `a_la_venta`: ese campo se calcula en cada lectura con la hora actual, para que la apertura de la
  venta y el cierre 1 h antes del evento se vean en el momento exacto.
- **Write-through:** después del commit de cada caso de uso que cambia el inventario de un evento,
  sales recalcula su disponibilidad y la escribe en Redis con TTL de 5 s. Hoy son, al menos:
  `ReservarEntradas`, `VencerReservas`, `VencerOrdenSinIntento`, `AplicarResultadoDePago`,
  `SincronizarInventario` / `SincronizarCatalogo` y `SuspenderEvento`. El change confirma la lista
  completa.
- La disponibilidad sigue con `Cache-Control: no-store`.
- Las reservas siguen validando contra la base con lock. La caché no se consulta para decidir una
  reserva.
- **Base de la caché del servicio**, según las reglas de ADR-0003: cliente de Redis con timeout
  (`CACHE_TIMEOUT_SEGUNDOS`, 0.5 s por defecto) y 0.2 s de conexión; get y set con TTL que nunca
  lanzan y loguean `cache_no_disponible`; circuit breaker propio, no `pybreaker` (ver ADR-0003; 5 fallos
  seguidos lo abren y vuelve a probar a los 10 s), con su estado en la memoria del proceso (no en Redis
  como los breakers de los clientes HTTP); contadores
  `sales:cache:stats:disponibilidad:aciertos|fallos` en el mismo pipeline de la lectura y errores en la memoria
  del proceso.
- `SALES_CACHE_HABILITADA`, encendida por defecto, con aviso al arrancar si está apagada.
- `GET /api/v1/cache/estadisticas`, para un usuario `admin` o `sales:admin`, o con un token de
  servicio con `sales:stats_reader` (el rol todavía no existe en identity; el simulador lee con la
  cuenta `admin`), con el formato común del
  ADR (dato `disponibilidad`).

## Por qué

En una venta disputada, la disponibilidad cambia con cada reserva. Si se borrara la clave en cada
cambio, la caché estaría casi siempre vacía y las lecturas caerían juntas en la base; reescribirla
después de cada cambio la mantiene llena.

## Pruebas

Con Redis de testcontainers: la base (timeout contado como error, breaker que se abre y se
cierra, endpoint de estadísticas con y sin autorización); después de reservar, de vencer una reserva, de aplicar un pago y de
sincronizar con catalog, el valor en Redis coincide con el que se recalcula desde la base; con la
copia en Redis, apenas pasa `inicio_venta` la respuesta ya dice `a_la_venta: true`, y apenas pasa
el cierre dice `false`, sin esperar a que venza la copia; el header
`no-store`; una reserva valida contra la base aunque la caché diga que hay lugar; con el interruptor
apagado no se escribe nada en Redis; con Redis caído responde lo mismo desde la base y loguea
`cache_no_disponible`. Las carreras entre escrituras solapadas no se prueban (riesgo residual del
ADR).

## Dependencias

Ninguna. Puede ir en paralelo con los issues 01 y 02.

## Comments

- 2026-12-12: creado a partir de la entrevista con `/grilling`. Bloqueado hasta validar ADR-0003 en el PR
  de documentación.
- 2026-12-12: ready-for-agent. ADR-0003 aceptado después de revisarlo punto por punto.
- 2026-12-13: done con el PR #219 (`etapa2-sales-cache-disponibilidad`).
