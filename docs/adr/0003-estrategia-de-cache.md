# ADR-0003 — Estrategia de caché

- **Estado:** aceptada
- **Fecha:** 2026-12-12
- **Spec:** [`estrategia-de-cache`](../../.scratch/estrategia-de-cache/spec.md)

La decisión inicial de la Etapa II cubrió dos lecturas calientes: el **listado público de
eventos** de catalog y la **disponibilidad** de un evento en sales. Ambas usan el Redis del
compose, y cada servicio decide su propia política. El motor de Recommendations incorpora
candidatos, agregados y resultados en el mismo Redis, según el
[ADR-0005](0005-estrategia-de-recomendacion-hibrida-de-eventos.md). El listado se invalida con una
**versión del catálogo**, que sube al publicar un evento. La disponibilidad se mantiene por
**write-through**: después de cada cambio de inventario, sales la recalcula y la escribe en Redis.
Lo decidimos así porque un evento publicado ya no se edita ni se despublica, así que el listado
cambia solo al publicar. La disponibilidad, en cambio, cambia con cada reserva: si se borrara la
clave en cada cambio, en una venta disputada la caché estaría casi siempre vacía y todas las
lecturas caerían juntas en la base. La caché nunca decide una venta: las reservas siempre validan
contra la base con lock, así que un valor viejo puede mostrar lugares que ya no hay, pero no puede
provocar una doble venta.

## Qué se cachea

| Dato | Dónde | Clave | TTL | Cuándo se actualiza | Header HTTP |
|---|---|---|---|---|---|
| Listado público (`GET /api/v1/events`, landing `/events` y el polling de sales) | Redis, en el caso de uso `ListarEventos` de catalog | `catalog:cache:eventos:v<N>:<parámetros>` | 60 s | `PublicarEvento` sube la versión `N` después del commit y antes de avisar a sales; las claves viejas vencen solas | `Cache-Control: public, max-age=10` |
| Disponibilidad de un evento (`GET /api/v1/events/{id}/availability` y la página `/eventos/{id}`) | Redis, en sales: el inventario (lugares libres, fechas de venta y estado); `a_la_venta` se calcula en cada lectura con la hora actual | `sales:cache:disponibilidad:<evento>` | 5 s | Write-through después del commit de cada cambio de inventario: reserva, vencimiento, resultado del pago y sincronización con catalog | `Cache-Control: no-store`, sin cambios |
| Candidatos de Recommendations | Redis, compartidos entre usuarios | `recommendations:cache:candidatos:<desde>:<máximo>:<desde_futuro>:<provincia>:<ciudad>` | 60 s; última pasada completa (`:ultimo`) utilizable hasta 300 s por defecto | Cache-aside desde la API de Catalog; no se invalidan por cambios de usuario | — |
| Entradas vendidas por evento | Redis, agregado compartido de Sales; no incluye el historial personal | `recommendations:cache:ventas` | 60 s | Cache-aside desde la API de Sales; vence por TTL | — |
| Resultados de Recommendations | Redis, aislados por usuario o anónimo | `recommendations:cache:resultado:<identidad>:<zona+tipos>:<contexto>:<estrategia>:<límite>` | 60 s | Se invalidan para ese usuario al guardar o limpiar preferencias o al registrar una vista nueva; no se guardan resultados parciales o degradados | — |

Catalog no tiene un endpoint público de detalle: el detalle del evento que ve el comprador es la
disponibilidad de sales. Sí tiene una consulta entre servicios, `GET /api/v1/events/{evento_id}`
(token de servicio `catalog:reader` o `admin`), que sales usa para sincronizar un evento cuando
catalog le avisa que se publicó. **No se cachea**: la usa un solo cliente, una vez por aviso, busca
por clave primaria (mediana medida de 4 ms) y una copia vieja haría que sales sincronizara con datos
atrasados.

## Política de Recommendations

- El inicio de la ventana de candidatos se agrupa por semana. La copia `:ultimo` es de la
  misma consulta y solo se actualiza con un barrido completo. Al servirla tras una caída de
  Catalog se revalida la ventana de venta con la hora actual y se informa `candidatos_de_cache`;
  sin copia utilizable se responde 503. Si falla Sales, el motor renormaliza sin sus señales
  y avisa `sales_no_disponible`.
- Preferencias y vistas persisten en PostgreSQL; el resultado se recalcula cuando la caché
  no está disponible. No hay invalidación por compras ni un consumidor de eventos para esa
  caché: el agregado de vendidos y los resultados vigentes vencen por TTL. La alineación
  con Redis Streams, outbox y contratos de eventos versionados sigue pendiente con el equipo.
- `RECOMMENDATIONS_CACHE_HABILITADA` (por defecto `true`) desactiva lecturas, escrituras e
  invalidación. `RECOMMENDATIONS_CACHE_TTL_SEGUNDOS` y
  `RECOMMENDATIONS_FALLBACK_CANDIDATOS_MAX_SEGUNDOS` configuran 60 y 300 s por defecto.
- El breaker en memoria abre tras cinco fallos consecutivos y vuelve a admitir intentos
  después de 10 s. `RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS` configura el timeout de socket
  (0,5 s por defecto; conexión: 0,2 s), no un plazo total que incluya DNS y las operaciones
  del pedido. La API expone aciertos, fallos y errores del proceso; los contadores por dato
  se reflejan en Redis a mejor esfuerzo, con prefijo `recommendations:cache:stats:`.
- En la [validación final](../validacion-recommendations-etapa2.md), con Redis detenido,
  el motor devolvió HTTP 200 con resultados, pero tardó **27,56 s**. Un intento previo
  agotó los 22 s del cliente. El fallback es funcional, no una garantía de latencia.

## Reglas comunes

- **Un solo Redis**, el del compose, que también guarda locks y límites. Cada clave de caché lleva
  el prefijo de su servicio (`catalog:cache:`, `sales:cache:`, `recommendations:cache:`) y
  las entradas de datos tienen TTL.
- **Memoria: `maxmemory 512mb` con `maxmemory-policy noeviction`.** Redis nunca borra claves por su
  cuenta: si borrara un lock de butaca para hacer lugar, dos personas podrían tomar la misma butaca.
  Los locks y los límites también tienen TTL, así que una política que "solo desaloja claves con
  TTL" tampoco sirve. Al llegar al tope, Redis rechaza escrituras: la caché falla en silencio y se
  lee de la base, y una reserva devuelve error, nunca una doble venta. Tamaños medidos con el
  dataset ampliado de 1.500 eventos: una página del listado pesa pocos KB; la disponibilidad de un
  evento va de unos pocos KB (mediana de 70 butacas numeradas) a unos 300 KB (el más grande, 3.000
  butacas); los 1.500 eventos cacheados a la vez ocuparían unos 75 MB. Se toma 512 MB por
  precaución, con margen para el dataset de 5.000 eventos (unos 250 MB en el peor caso) y para el
  stress test. Toda clave de caché vence, así que la memoria no crece sin límite.
- **Si Redis falla, se lee de la fuente.** Catalog y Sales leen su base; Recommendations
  vuelve a consultar sus APIs proveedoras y su persistencia local. Se loguea `cache_no_disponible` y una invalidación fallida
  se ignora, porque el TTL la corrige. Un circuit breaker deja de consultar Redis después de 5 fallos
  seguidos y vuelve a probar a los 10 s. Ese breaker guarda su estado **en la memoria del proceso**,
  no en Redis como los breakers que sales ya tiene para catalog y payments: se abre justamente
  cuando Redis falla.
- **Timeout en Catalog y Sales:** 0.5 s por operación (`CACHE_TIMEOUT_SEGUNDOS`) y 0.2 s
  para conectar. Un timeout cuenta como error en las
  estadísticas. Los 0.5 s son el **plazo total** de la operación, con la resolución DNS, la
  conexión y el comando: los timeouts del socket no cubren el DNS, que con el contenedor de Redis
  detenido tarda unos 4 s en fallar (medido en sales).
- **El breaker no serializa:** `pybreaker` mantiene un lock durante toda la llamada protegida, así
  que dentro de un proceso las operaciones pasan de a una. Con Redis caído, 10 lecturas simultáneas
  de sales tardaron 19 s cada una. La caché usa un breaker propio que solo protege los cambios de
  estado y deja pasar una sola prueba al reabrir (sales: `CorteDeCache`).
- **Interruptor de caché** por servicio: `CATALOG_CACHE_HABILITADA`, `SALES_CACHE_HABILITADA` y
  `RECOMMENDATIONS_CACHE_HABILITADA`,
  encendidos por defecto. Apagado, el servicio lee de la base, no escribe ni invalida nada en Redis y
  avisa al arrancar. Los headers HTTP no cambian. Permite comparar en el stress test tres corridas:
  sin caché, solo catalog, y catalog y sales.
- **Estadísticas:** contadores de aciertos y fallos por dato en la carpeta de cada servicio
  (`catalog:cache:stats:listado:aciertos`, `catalog:cache:stats:listado:fallos`,
  `sales:cache:stats:disponibilidad:aciertos`, ...), con las mismas palabras que el endpoint de
  estadísticas. Los errores de Redis, incluidos los timeouts, se cuentan en la memoria del proceso,
  porque con Redis caído no se pueden guardar ahí. Cada servicio
  los expone en `GET /api/v1/cache/estadisticas`, para un usuario `admin` o `<servicio>:admin`, o con un
  token de servicio con el rol `<servicio>:stats_reader` (la misma autorización que define la spec
  del dashboard para las estadísticas de cada servicio), con este
  formato, igual en todos, para que el stress test los lea de la misma manera:

  ```json
  {
    "servicio": "catalog",
    "habilitada": true,
    "errores": 0,
    "datos": {
      "listado": {"aciertos": 930, "fallos": 70, "tasa_aciertos": 0.93}
    }
  }
  ```

  `tasa_aciertos` es `aciertos / (aciertos + fallos)`, o `null` si todavía no hubo lecturas. El
  enunciado no pide estas estadísticas: sirven para mostrar en el informe del stress test cuánto
  aportó la caché, junto con las latencias de Locust. El simulador las lee con la cuenta `admin` del
  entorno de prueba. Cuando exista el dashboard, su endpoint general puede sumar la tasa de aciertos
  como indicador.
- **Versión antes del aviso:** en catalog, la versión del catálogo sube después del commit de la
  publicación y antes de avisar a sales (`PUT /api/v1/events/{id}/inventory`). Así, cualquier
  lectura del listado posterior al aviso, como la reconciliación periódica de sales, ya ve el
  evento.
- **Lo que depende de la hora no se cachea:** la copia de la disponibilidad guarda el inventario, y
  `a_la_venta` (abierta desde `inicio_venta` y hasta el cierre, 1 h antes del evento) se calcula en
  cada lectura con la hora actual. Si se cacheara el resultado, en la apertura de una venta, cuando
  más gente mira y nadie reservó todavía, la copia seguiría diciendo "todavía no está a la venta"
  hasta 5 s después, mientras quien llama a la API directo ya puede reservar.
- **Sin paquete obligatorio:** cada servicio implementa su caché cumpliendo estas reglas. Si al
  implementar el segundo servicio el código común se repite, se puede extraer a un paquete
  compartido, pero no es un requisito de la estrategia.

## Considered Options

- **Caché en dos niveles (memoria del proceso y Redis):** agrega la invalidación entre réplicas y
  un valor viejo más difícil de razonar, a cambio de ahorrar un viaje de red que en estas lecturas
  no es el cuello de botella. Descartada.
- **Borrar la disponibilidad en cada cambio (cache-aside), con lock para recalcular:** con muchas
  reservas por segundo, la clave se borra antes de que alguien la lea, y el lock serializa las
  lecturas en lugar de repartirlas. Descartada a favor del write-through.
- **Solo TTL, sin invalidar:** un evento recién publicado tardaría hasta un TTL completo en
  aparecer, y la disponibilidad necesitaría un TTL tan corto que casi no cachearía. Descartada.
- **Cassandra** (sugerida en la minuta del 2026-12-09): agrega una base más para operar sin un
  problema de escritura que lo justifique. Descartada.
- **Paquete compartido como primer paso:** evitaría duplicar el cliente, el breaker y las
  estadísticas, pero bloquearía a catalog y sales hasta que platform lo integre. Descartado: cada
  servicio puede avanzar por separado y el contrato de estadísticas mantiene la forma común.
- **Un Redis dedicado a caché:** aísla la caché de los locks y permitiría desalojar por LRU, pero
  suma un servicio al compose. Queda como mejora para producción.
- **Caché HTTP en un CDN o proxy:** no hay CDN en el compose. Los headers `Cache-Control` quedan
  listos para uno.

## Consequences

- La disponibilidad puede mostrar datos de hasta unos segundos atrás. Si dos escrituras se solapan,
  puede quedar un valor viejo hasta la próxima escritura o hasta que venza el TTL de 5 s. No se
  prueba de forma determinista. En picos de solo lectura hay una ráfaga a la base cada 5 s por
  evento.
- Un evento publicado aparece en el listado en la lectura siguiente por la versión del catálogo,
  pero un cliente HTTP puede seguir mostrando su copia hasta 10 s por `max-age`.
- Si en el futuro un evento publicado se puede editar, cancelar o despublicar, ese caso de uso
  también tiene que subir la versión del catálogo.
- Todo caso de uso nuevo que cambie el inventario de sales tiene que escribir la disponibilidad
  después del commit.
- Un Redis caído no corta la venta, pero toda la carga de lectura vuelve a la base.
- La reconciliación periódica de sales recorre el listado por páginas. Si se publica un evento
  durante el recorrido, una página puede salir de la versión vieja y la siguiente de la nueva, y ese
  ciclo puede saltear o repetir un evento. Ya pasa sin caché, porque cada página es una consulta
  aparte, y el ciclo siguiente lo corrige.
- Si se carga el dataset de 5.000 eventos o crece el tamaño de los eventos, hay que volver a medir
  la memoria contra los 512 MB.
