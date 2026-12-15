# Listado público de eventos con caché

Status: done

Ver [la spec](../spec.md) y [ADR-0003](../../../docs/adr/0003-estrategia-de-cache.md).

## Qué se pide

- `ListarEventos` lee primero de Redis, con la clave `catalog:cache:eventos:v<N>:<parámetros>`
  (página, tamaño, texto, desde y hasta) y un TTL de 60 s. Si no está, consulta la base y guarda el
  resultado.
- La **versión del catálogo** `N` vive en Redis. `PublicarEvento` la sube después del commit y
  antes de que la API o la página del owner avisen a sales (`notificar_publicacion`). Si falla la
  suba, se ignora: el TTL corrige.
- La consulta entre servicios `GET /api/v1/events/{evento_id}` no se cachea (ver ADR-0003).
- `GET /api/v1/events` responde `Cache-Control: public, max-age=10`.
- **Base de la caché del servicio**, según las reglas de ADR-0003: cliente de Redis con timeout
  (`CACHE_TIMEOUT_SEGUNDOS`, 0.5 s por defecto) y 0.2 s de conexión; get y set con TTL que nunca
  lanzan y loguean `cache_no_disponible`; circuit breaker propio, no `pybreaker` (ver ADR-0003; 5 fallos
  seguidos lo abren y vuelve a probar a los 10 s), con su estado en la memoria del proceso (no en Redis
  como los breakers de los clientes HTTP); contadores
  `catalog:cache:stats:listado:aciertos|fallos` en el mismo pipeline de la lectura y errores en la memoria
  del proceso.
- `CATALOG_CACHE_HABILITADA`, encendida por defecto, con aviso al arrancar si está apagada.
- `GET /api/v1/cache/estadisticas`, para un usuario `admin` o `catalog:admin`, o con un token de
  servicio con `catalog:stats_reader` (el rol todavía no existe en identity; el simulador lee con la
  cuenta `admin`), con el formato común del
  ADR (dato `listado`).

La landing `/events` y el polling de sales usan el mismo caso de uso, así que no necesitan cambios
propios.

## Por qué

El listado es la lectura más repetida durante una venta, y cambia solo al publicar un evento: un
evento publicado no se edita ni se despublica.

## Pruebas

Con Redis de testcontainers: la base (timeout contado como error, breaker que se abre y se
cierra, endpoint de estadísticas con y sin autorización); la segunda lectura sale de la caché (cuenta un acierto); después de
publicar, la lectura siguiente trae el evento nuevo; cuando sales recibe el aviso, el listado ya incluye
el evento (la versión subió antes del aviso); un borrador nunca aparece; el header
`max-age=10`; con el interruptor apagado no se escribe nada en Redis; con Redis caído responde lo
mismo desde la base y loguea `cache_no_disponible`.

## Dependencias

Ninguna. Puede ir en paralelo con los issues 01 y 03.

## Comments

- 2026-12-12: creado a partir de la entrevista con `/grilling`. Bloqueado hasta validar ADR-0003 en el PR
  de documentación.
- 2026-12-12: ready-for-agent. ADR-0003 aceptado después de revisarlo punto por punto.
- 2026-12-13: ajustes que salieron de implementar la caché de sales
  (`etapa2-sales-cache-disponibilidad`), con sus mediciones en Docker:
  - El timeout es un plazo total por operación, con el DNS incluido. Sales corre cada operación en
    un pool acotado de hilos y espera el resultado con plazo, para no acumular hilos ni conexiones.
  - El breaker no puede ser `pybreaker`: su lock serializa las llamadas. Con Redis caído, 10
    lecturas simultáneas tardaban 19 s cada una; con el breaker propio, 0,57 s.
  - Los contadores se llaman `aciertos` y `fallos`, como en el endpoint de estadísticas.
  - El código de sales (`sales/infrastructure/cache_inventario.py`: `CorteDeCache` y
    `EjecutorConPlazo`) sirve de referencia, o para extraer un paquete común si se repite.
- 2026-12-14 (cierre de la Etapa II): obligatorio para cerrar la Etapa II; va antes de la comparación con y sin caché del simulador.
- 2026-12-14: done con el change `etapa2-catalog-cache-listado`. Pasó a ser obligatorio para cerrar la
  Etapa II (decisión Q2). La base de la caché es copia de la de sales. Los contadores del endpoint se
  leen de Redis, como en sales. Verificado en Docker: la segunda lectura sale de la caché, al publicar
  la versión sube y el evento aparece en la lectura siguiente, y con Redis detenido o colgado el listado
  responde desde la base.
