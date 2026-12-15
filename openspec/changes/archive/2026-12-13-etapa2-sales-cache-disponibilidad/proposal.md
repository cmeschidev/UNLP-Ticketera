## Why

Durante una venta disputada, miles de personas miran el mismo evento al mismo tiempo y cada vista
de `/eventos/{id}` o de `GET /api/v1/events/{id}/availability` recalcula la disponibilidad desde la
base de sales, compitiendo con las reservas. Con el dataset ampliado, un evento grande tiene hasta
3.000 butacas numeradas. Es el desafío técnico "Estrategias de cache" de la **Etapa II** de
`docs/requerimientos.pdf` (qué cachear, dónde, invalidación y TTL), definido en
[ADR-0003](../../../docs/adr/0003-estrategia-de-cache.md) e implementado acá como el issue 03 de
`.scratch/estrategia-de-cache/`.

## What Changes

- **Copia de la disponibilidad en Redis:** `ConsultarDisponibilidad` lee primero la copia del
  inventario del evento (`sales:cache:disponibilidad:<evento>`, TTL 5 s) y, si no está, lee la base
  y la guarda. `a_la_venta` se sigue calculando en cada lectura con la hora actual, así que la
  apertura y el cierre de la venta no esperan a que venza la copia.
- **Write-through:** después del commit de cada caso de uso que cambia el inventario de un evento
  (reservar, vencer una reserva, aplicar el resultado de un pago, vencer una orden sin intento,
  sincronizar con catalog y suspender un evento), sales vuelve a leer el inventario de la base y
  reescribe la copia.
- **Las reservas no cambian:** siguen validando contra la base con lock. La caché solo se usa para
  mostrar.
- **La respuesta sigue con `Cache-Control: no-store`.** Cambia el requisito "Disponibilidad sin
  caché compartida": la respuesta puede salir de la copia en Redis, con unos segundos de atraso
  como máximo.
- **Base de la caché de sales:** cada operación tiene un plazo total de `CACHE_TIMEOUT_SEGUNDOS`
  (0.5 s) que incluye la resolución del nombre de Redis, sin reintentos y con 8 operaciones en curso
  como máximo; lecturas y escrituras que nunca cortan el pedido y vuelven a la base con un log
  `cache_no_disponible`; un corte propio en la memoria del proceso (5 fallos, 10 s, una sola prueba
  a la vez). Las escrituras de la copia se ordenan por el momento de la lectura de la base.
- **Interruptor** `SALES_CACHE_HABILITADA`, encendido por defecto, con aviso al arrancar si está
  apagado.
- **Estadísticas:** contadores de aciertos y fallos en Redis y errores en memoria, expuestos en
  `GET /api/v1/cache/estadisticas` con el formato común del ADR, para `admin`, `sales:admin` o un
  token de servicio con `sales:stats_reader`.

## Capabilities

### New Capabilities

- `sales/cache`: comportamiento común de la caché de sales: degradación ante fallas de Redis,
  breaker, interruptor y estadísticas.

### Modified Capabilities

- `sales/availability`: la disponibilidad se sirve desde una copia en Redis mantenida por
  write-through, con `a_la_venta` calculado en cada lectura; reemplaza "Disponibilidad sin caché
  compartida".

## Impact

- **Código de sales:**
  - el puerto de la caché en `domain/puertos.py`;
  - los casos de uso de `application/inventario.py`, `reservas.py` y `compras.py`, que escriben la
    copia después del commit;
  - la caché en Redis y su serialización en `infrastructure/`;
  - `settings.py` y `container.py`;
  - el endpoint de disponibilidad y la página `/eventos/{id}`, que pasan a usar la caché;
  - un router nuevo de estadísticas.
- **API:** un endpoint nuevo, `GET /api/v1/cache/estadisticas`. `GET .../availability` no cambia
  su contrato.
- **Variables nuevas:** `SALES_CACHE_HABILITADA` y `CACHE_TIMEOUT_SEGUNDOS`, con valores por
  defecto. Este change se las pasa a sales en el `docker-compose.yml`.
- **Sin migraciones ni dependencias nuevas:** `redis` ya está en sales. La caché no usa `pybreaker`.
- **Fuera de alcance, para un change aparte de resiliencia de Redis en sales:** los locks rápidos y
  los límites de invitados tampoco acotan la resolución del nombre de Redis, y los breakers de
  catalog y payments (`pybreaker`) hacen sus llamadas de a una por proceso (design, Risks).
- **Rollback:**
  - con `SALES_CACHE_HABILITADA=false`, sales vuelve a leer siempre de la base sin redesplegar
    código;
  - si hace falta, se revierte el merge del change: no hay datos persistidos que migrar, y las
    claves de Redis vencen solas en 5 s.
