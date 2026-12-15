# Spec: estrategia de caché

Status: ready-for-agent

Etapa II. Surge de una entrevista con `/grilling` del 2026-12-12, que retoma lo que la minuta del
2026-12-09 (`docs/reuniones/2026-12-09-etapa2.md`) dejó pendiente. La decisión de fondo está en
[ADR-0003](../../docs/adr/0003-estrategia-de-cache.md) y los términos, en
[`GLOSSARY.md`](../../GLOSSARY.md).

## Problem Statement

El enunciado de la Etapa II pide definir qué cachear, dónde, con qué política de invalidación y con
qué TTL según el tipo de dato, y después comparar el sistema con y sin caché en el stress test. Hoy
no hay caché de datos de negocio: el listado público de eventos consulta la base de catalog en cada
pedido y la disponibilidad de un evento responde `no-store` y recalcula desde la base de sales. Redis
ya está en el compose, pero solo para locks y límites. En una venta masiva, miles de personas miran
el mismo evento al mismo tiempo, y cada vista es una consulta a la base que compite con las reservas.

## Solution

Catalog cachea en Redis el listado público, que se invalida con la **versión del catálogo** al
publicar un evento. Sales cachea la disponibilidad de cada evento y la reescribe después de cada
cambio de inventario. Si Redis falla, los dos servicios leen de la base sin cortar nada. Cada
servicio tiene un **interruptor de caché** y expone sus aciertos, fallos y errores, para que el
stress test compare corridas sin caché, solo con la de catalog, y con las dos. Cada servicio
implementa su caché por separado, con las mismas reglas y el mismo formato de estadísticas.

## User Stories

1. Como visitante, quiero que el listado de eventos cargue rápido aunque haya mucha gente mirándolo, para encontrar el evento sin esperas.
2. Como visitante, quiero ver un evento recién publicado en el listado sin demora, para no perderme el inicio de la venta.
3. Como comprador, quiero ver la disponibilidad de un evento casi al instante, aunque tenga unos segundos de atraso, para elegir dónde sentarme durante una venta disputada.
4. Como comprador, quiero que la reserva confirme si el lugar sigue libre aunque la pantalla diga otra cosa, para no comprar una entrada que ya se vendió.
5. Como integrante del equipo, quiero que una caída de Redis no corte la venta, para que la caché sea una mejora y no un punto de falla.
6. Como integrante del equipo, quiero apagar la caché de cada servicio por configuración, para comparar en el stress test el sistema con y sin caché.
7. Como integrante del equipo, quiero consultar los aciertos, fallos y errores de la caché de cada servicio, para medir su efecto antes y después de cada corrida.

## Implementation Decisions

Numeradas como las preguntas de la entrevista.

- **Alcance (Q1).** Se cachean el listado público de catalog (`GET /api/v1/events`, la landing
  `/events` y el polling de sales, que pasan por `ListarEventos`) y la disponibilidad de sales
  (`GET /api/v1/events/{id}/availability` y la página `/eventos/{id}`). Catalog no tiene un endpoint
  público de detalle. Las recomendaciones quedan pendientes y se suman después a esta misma caché.
- **Atraso aceptado (Q2).** La disponibilidad puede tener unos segundos de atraso. Las reservas
  siempre validan contra la base con lock, así que la caché nunca provoca una doble venta.
- **Listado (Q3).** Se cachea en `ListarEventos`, con la clave
  `catalog:cache:eventos:v<N>:<parámetros>` y un TTL de 60 s. Un evento publicado no se edita, no se
  despublica ni se borra (`EditarEvento` solo edita borradores), así que solo `PublicarEvento` sube
  la versión, después del commit y antes de avisar a sales. La consulta entre servicios
  `GET /api/v1/events/{evento_id}`, que sales usa al recibir ese aviso, no se cachea (ajustado al
  revisar los cambios de `inventario-directo`).
- **Dónde (Q4).** Redis es la única caché de datos. No hay caché en la memoria del proceso. El
  listado responde `Cache-Control: public, max-age=10` y la disponibilidad sigue con `no-store`.
- **Fallas (Q5).** Si Redis falla, se lee de la base y se loguea `cache_no_disponible`. Una
  invalidación fallida se ignora porque el TTL la corrige. Un circuit breaker deja de consultar Redis
  después de 5 fallos seguidos y vuelve a probar a los 10 s. No es `pybreaker`, que serializa las
  llamadas (ver ADR-0003). Ese breaker guarda su estado en la memoria del proceso, no en Redis.
- **Disponibilidad (Q6).** Write-through: después del commit de cada cambio de inventario
  (reserva, vencimiento, resultado del pago y sincronización con catalog), sales recalcula la
  disponibilidad de ese evento y la escribe en Redis con un TTL de 5 s. La copia guarda el
  inventario; `a_la_venta` se calcula en cada lectura con la hora actual, para que la apertura y el
  cierre de la venta no esperen a que venza la copia (ajustado en la revisión del ADR).
- **Interruptor (Q7).** `CATALOG_CACHE_HABILITADA` y `SALES_CACHE_HABILITADA`, encendidos por
  defecto, con un aviso al arrancar si están apagados. Apagado, el servicio lee de la base, no
  escribe ni invalida nada en Redis y no cambia los headers HTTP.
- **Estadísticas (Q8).** Contadores en Redis por dato, en la carpeta de cada servicio
  (`catalog:cache:stats:listado:aciertos`, `catalog:cache:stats:listado:fallos`,
  `sales:cache:stats:disponibilidad:aciertos`, ...), que se incrementan en el mismo pipeline de la
  lectura. Los errores de Redis se cuentan en la memoria del proceso. Cada servicio los expone en
  `GET /api/v1/cache/estadisticas`, para un usuario `admin` o `<servicio>:admin`, o con un token de
  servicio con `<servicio>:stats_reader` (como define la spec del dashboard), con el formato común del
  ADR-0003 (`servicio`, `habilitada`, `errores` y, por dato, `aciertos`, `fallos` y
  `tasa_aciertos`).
- **Sin paquete obligatorio (Q9, revisada).** Cada servicio implementa su cliente con timeout, su
  breaker, get y set con TTL que fallan en silencio, sus contadores, su interruptor y su endpoint de
  estadísticas, cumpliendo las reglas del ADR. Así cualquier integrante puede tomar el issue de un
  servicio sin esperar a otro. Si el código común se repite, se puede extraer a un paquete después.
  En la entrevista se había elegido un paquete compartido `ticketera-cache` como primer paso; se
  cambió al revisar el ADR para no bloquear a catalog y sales detrás de platform.
- **Timeout (Q10).** 0.5 s por operación por defecto y 0.2 s para conectar. Los timeouts cuentan
  como errores. Los 0.5 s son el plazo total, con el DNS incluido (ajustado al implementar sales).
- **Un solo Redis (Q11).** El del compose, con prefijo por servicio. `CACHE_TIMEOUT_SEGUNDOS` se
  define una vez en `.env` y el compose lo pasa a cada servicio. Toda clave de caché lleva TTL.
  Redis queda con `maxmemory 512mb` y `maxmemory-policy noeviction`: nunca borra claves por su
  cuenta, porque podría borrar un lock de butaca (ajustado en la revisión del ADR, con 512 MB por
  precaución según los tamaños medidos con el dataset ampliado).
- **Documentación (Q12).** ADR-0003, los términos del glosario y esta spec con un issue por pieza.
- **Orden (Q13).** Primero un PR solo de documentación, para validar la estrategia antes de escribir código;
  después los tres issues en paralelo, sin dependencias entre sí.
- **Issues (Q15).** Tres issues. Las corridas comparativas quedan en la spec del simulador
  (`.scratch/simulador-stress/spec.md`), que referencia el ADR.

## Issues

| Issue | Servicio | Depende de | Estado |
|---|---|---|---|
| [01 — Redis configurado para la caché](issues/01-platform-redis-compose.md) | platform | — | done |
| [02 — Listado público con caché](issues/02-catalog-listado.md) | catalog | — | ready-for-agent |
| [03 — Disponibilidad con write-through](issues/03-sales-disponibilidad.md) | sales | — | done (#219) |

## Testing Decisions

- **Qué es un buen test (Q14):** se prueba el comportamiento observable (qué responde el servicio,
  qué queda en Redis, qué cuentan las estadísticas), con un Redis real de testcontainers, como el
  resto de las pruebas de integración.
- **Base de cada servicio (catalog y sales):** get y set con TTL, los contadores de aciertos y
  fallos, el interruptor apagado sin tocar Redis, el timeout contado como error, el breaker que se
  abre después de N fallos y se cierra solo, y el endpoint de estadísticas con el formato del ADR,
  con y sin autorización.
- **Catalog:** la segunda lectura sale de la caché; `PublicarEvento` sube la versión y la lectura
  siguiente trae el evento nuevo; un evento no publicado nunca aparece; el listado envía
  `max-age=10`.
- **Sales:** después de reservar, de vencer una reserva, de aplicar un pago y de sincronizar con
  catalog, el valor en Redis coincide con el que se recalcula desde la base; la disponibilidad sigue
  con `no-store`; una reserva valida contra la base aunque la caché diga que hay lugar.
- **Redis caído:** con el contenedor parado o un puerto inválido, las dos lecturas responden lo
  mismo desde la base y loguean `cache_no_disponible`.
- **Fuera de las pruebas:** las carreras entre escrituras de write-through solapadas no se prueban
  de forma determinista; quedan como riesgo residual en el ADR. El stress test mide rendimiento, no
  la corrección de la caché.

## Out of Scope

- La caché de recomendaciones, hasta que exista el servicio.
- Cachear la actividad de las últimas 24 h, las reservas u otras lecturas que no sean las dos de
  arriba.
- Un Redis dedicado a caché, un CDN o un proxy HTTP.
- Caché en la memoria del proceso.
- Cassandra.

## Further Notes

- El enunciado (`docs/requerimientos.pdf`) pide la estrategia de caché en la Etapa II. No hay
  Etapa III: la comparación con y sin caché se hace en el stress test de la Etapa II.
- La minuta del 2026-12-09 lista candidatos y estrategias. Las descartadas están en el ADR, con el
  motivo.

## Comments

- 2026-12-12: creada a partir de la entrevista con `/grilling`. Falta validar el ADR-0003 en el PR de
  documentación; lo valida quien desarrolla la caché.
- 2026-12-12: ADR-0003 aceptado. Los issues 01, 02 y 03 pasan a ready-for-agent.
- 2026-12-13: issues 01 y 03 done; queda el 02 (listado de catalog), ready-for-agent.
- 2026-12-14: [ADR-0003](../../docs/adr/0003-estrategia-de-cache.md) registra la caché entregada
  por Recommendations. Su seguimiento está en [recommendations](../recommendations/spec.md);
  no se cambia el estado de los issues de Catalog y Sales en este cierre.
