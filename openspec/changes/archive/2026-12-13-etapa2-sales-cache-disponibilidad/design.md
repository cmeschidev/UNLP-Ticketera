## Context

La motivación está en `proposal.md`, y la estrategia de todo el proyecto, en
[ADR-0003](../../../docs/adr/0003-estrategia-de-cache.md).

Hoy funciona así:
- `ConsultarDisponibilidad` (`application/inventario.py`) abre una lectura
  (`LecturaSql`), trae el agregado `InventarioDeEvento` con sus sectores y asientos, y calcula
  `a_la_venta(ahora)`.
- La usan el endpoint `GET /api/v1/events/{id}/availability` (`presentation/api/inventario.py`,
  `Cache-Control: no-store`) y la página `/eventos/{id}` (`presentation/pages/evento.py`).
- Redis ya está en sales para locks rápidos, límites de invitados y el estado de los breakers de
  catalog y payments (`infrastructure/redis_client.py`, timeout corto y sin reintentos).

El inventario de un evento cambia **solo** en estos seis lugares. Se revisaron los llamados a
`apartar`, `liberar_inventario`, `confirmar_inventario`, `crear`, `actualizar` y `suspender`:

| Caso de uso | Archivo | Cambio |
|---|---|---|
| `ReservarEntradas` | `reservas.py` | `apartar`: asientos `RESERVADO`, cupo reservado |
| `VencerReservas.vencer` | `reservas.py` | `liberar_inventario` |
| `AplicarResultadoDePago` | `compras.py` | `confirmar_inventario` (aprobado) o `_vencer` → `liberar_inventario` |
| `VencerOrdenSinIntento` | `compras.py` | `_vencer` → `liberar_inventario` |
| `SincronizarInventario` | `inventario.py` | `crear` / `actualizar` (también desde `SincronizarCatalogo`) |
| `SuspenderEvento` | `inventario.py` | `suspender` (desde `SincronizarCatalogo`) |

`IniciarCheckout` pasa la reserva a `PROCESANDO_PAGO`, pero no toca el inventario: los asientos
siguen `RESERVADO`.

**Bounded context afectado:** solo sales. El agregado es `InventarioDeEvento`. No se agregan ni
cambian eventos de dominio ni contratos con otros servicios. Las llamadas a catalog y payments no
cambian.

## Goals / Non-Goals

**Goals:**
- Que una consulta de disponibilidad con la copia vigente no lea la base.
- Que la copia refleje cada cambio de inventario apenas se confirma.
- Que `a_la_venta` sea exacto al segundo.
- Que una falla de Redis no cambie ninguna respuesta.
- Que se pueda medir la tasa de aciertos y apagar la caché para comparar.

**Non-Goals:**
- Cachear otras lecturas de sales: reservas, órdenes, tickets, "mis compras".
- Usar la copia para decidir una reserva o un pago.
- Configurar Redis en el compose (`maxmemory` y variables): es el issue 01 de platform.
- Un paquete compartido de caché (ADR-0003, "Sin paquete obligatorio").
- Probar las carreras entre escrituras solapadas: es riesgo residual del ADR.

## Decisions

### D1. Qué se cachea, dónde, TTL e invalidación

| Qué | Dónde | Clave | TTL | Actualización |
|---|---|---|---|---|
| `InventarioDeEvento` completo (estado, fechas, ventana de ventas, sectores con cantidades y asientos con estado), sin `a_la_venta` | Redis compartido del compose, carpeta de sales | `sales:cache:disponibilidad:<evento_id>` | 5 s | Write-through después del commit de cada caso de uso de la tabla de Context; el TTL corrige una escritura perdida |
| Aciertos y fallos | Redis | `sales:cache:stats:disponibilidad:aciertos` y `:fallos` | sin TTL (2 contadores, memoria constante) | `INCR` en cada lectura |
| Errores de Redis | Memoria del proceso | — | — | Se suman en cada falla o timeout |

Se cachea **el agregado y no la respuesta HTTP**, por tres razones: la página y la API comparten la
copia; `a_la_venta` se calcula afuera con la hora actual (D4); y la forma de `DisponibilidadOut`
puede cambiar sin invalidar nada.

Alternativa descartada: cachear el JSON de la respuesta. Evitaría serializar el agregado, pero la
página no usa ese JSON y `a_la_venta` quedaría congelado.

Los contadores no tienen TTL: es una excepción a la regla del ADR, explícita y acotada, porque son
dos claves de tamaño fijo. El simulador lee la diferencia antes y después de cada corrida, así que
no hace falta reiniciarlos.

### D2. Puerto en el dominio, implementación en infraestructura

- **Puerto `CacheDeInventario`** en `domain/puertos.py`, con dos operaciones:
  - `leer(evento_id) -> InventarioDeEvento | None`: `None` si no hay copia o si falló;
  - `escribir(inventario) -> None`: nunca lanza.
- **`SinCache`:** un objeto nulo, que es el valor por defecto de todos los casos de uso. Así los
  tests unitarios y los llamados existentes no cambian.
- **Caso de uso `RefrescarDisponibilidad(lectura, cache)`** en `application/inventario.py`: lee el
  inventario de la base con una lectura nueva y lo escribe en la copia. Si el evento no existe, no
  escribe nada. Nunca lanza: si falla la lectura, loguea `cache_refresco_fallido` y la copia vieja
  vence sola, porque el cambio ya está confirmado.
- Los casos de uso cuyo repositorio no lee inventario (`VencerReservas`, `AplicarResultadoDePago`,
  `VencerOrdenSinIntento`, `ConsultarPagosEnCurso` y `ActualizarCompra`) reciben además
  `lectura_inventario`, obligatoria solo si se pasa una caché real.
- Los seis casos de uso de la tabla reciben `cache: CacheDeInventario = SinCache()` y llaman a
  `RefrescarDisponibilidad` **después** de salir del `with self.uow()`, es decir, después del
  commit, y solo si hubo cambio:
  - `ReservarEntradas`: solo en una reserva nueva, no en una repetida por idempotencia.
  - `VencerReservas.vencer`: si venció.
  - `AplicarResultadoDePago`: en `pagada` o `vencida`.
  - `VencerOrdenSinIntento`: si devuelve `True`.
  - `SincronizarInventario`: en `CREADO` o `ACTUALIZADO`.
  - `SuspenderEvento`: si suspendió.
- `SincronizarCatalogo`, `ConsultarPagosEnCurso` y `ActualizarCompra` arman internamente algunos
  de esos casos de uso y les pasan la misma caché.
- **`ConsultarDisponibilidad(lectura, cache, reloj)`:**
  1. `leer`.
  2. Sin copia: lee la base y escribe la copia, salvo que el evento no exista, que da 404 sin
     escribir nada.
  3. Calcula `a_la_venta(reloj.ahora())`.

Alternativa descartada: un decorador del repositorio que invalide al escribir. Escribiría dentro de
la transacción, antes del commit, y podría dejar en Redis un estado que después se revierte.

### D3. Implementación en Redis: `CacheDeInventarioRedis`

- **Serialización:** JSON con un conversor propio del agregado.
  - Las fechas van en ISO 8601 con zona y el `Precio` como string decimal.
  - Los enums van por su valor y los asientos como listas compactas `[id, fila, numero, estado]`,
    para achicar el tamaño: el evento más grande, de 3.000 butacas, ocupa unos 200 KB.
  - El ida y vuelta se prueba con igualdad del agregado.
  - Una copia que no se puede leer, por ejemplo de una versión anterior del formato, cuenta como
    fallo y se reescribe: el script ya sumó un acierto, así que se pasa de `aciertos` a `fallos`.
- **Lectura y contador en un solo viaje:** un script Lua hace `GET` de la copia e `INCR` del
  contador `aciertos` o `fallos` según el resultado, y devuelve el valor. El ADR pedía "el mismo
  pipeline de la lectura", pero con un pipeline no se sabe si es acierto o fallo antes de leer. El
  script lo resuelve en un solo viaje y de forma atómica.
- **Nombre de los contadores:** `aciertos` y `fallos`, las mismas palabras que la API de
  estadísticas. El ADR-0003 los llamaba `hit` y `miss`; se corrige en platform para que catalog use
  los mismos nombres.
- **Escritura ordenada** (D10): la copia es un hash con el JSON (`d`) y la marca de lectura (`v`);
  un script Lua la escribe con `EXPIRE 5` solo si no hay una marca más nueva guardada.
- **Cliente propio** con `crear_cliente_redis(url, timeout_seconds=CACHE_TIMEOUT_SEGUNDOS,
  connect_timeout_seconds=0.2)`, sin reintentos y con un pool de 8 conexiones como máximo.
- **Plazo total por operación** (D9) y **corte propio** (D11), que reemplazan al
  `pybreaker.CircuitBreaker` de la primera versión.
- **Errores:** `redis.RedisError`, `TimeoutError` y `OSError` se atrapan, suman 1 al contador
  en memoria (`threading.Lock`, porque los casos de uso corren en hilos) y loguean
  `cache_no_disponible` con la operación y el `evento_id`.

### D9. Plazo total por operación, DNS incluido

Al probar con Docker se vio que, con el contenedor de Redis detenido, resolver el nombre `redis`
tarda unos 3,9 s. Los timeouts de socket de redis-py no cubren la resolución del nombre. Encima,
`pybreaker.CircuitBreaker.call` toma un lock durante toda la llamada, así que las operaciones de un
proceso se hacían de a una: 10 consultas simultáneas con Redis detenido tardaron 19,4 s cada una.

- `CACHE_TIMEOUT_SEGUNDOS` es el **plazo total** de cada operación de la caché (leer, escribir y
  leer contadores): resolución del nombre, conexión, comando y respuesta, sin reintentos.
- Cada operación corre en un pool propio de **8 hilos** (`ThreadPoolExecutor`). Quien la pide
  espera el resultado hasta el plazo; si no llega, la operación cuenta como error (`TimeoutError`)
  y sigue con la base.
- **Sin acumulación:** un semáforo de 8 lugares se toma antes de mandar la operación al pool y se
  suelta cuando el hilo termina, no cuando vence el plazo. Si los 8 están ocupados porque Redis
  colgó, quien llega espera un lugar solo dentro de su plazo y después sigue con la base. Nunca hay
  más de 8 hilos, 8 conexiones ni operaciones en cola: el pool de conexiones también tiene 8.
- Un hilo que quedó colgado termina solo, cuando vence su timeout de socket (0,5 s) o la
  resolución del nombre falla (unos 4 s en Docker). Mientras tanto ocupa su lugar.
- Con Redis sano, una operación tarda alrededor de 1 ms; el salto de hilo agrega unos 0,1 ms.
- **La consulta sin copia escribe en segundo plano** (`escribir(..., esperar=False)`): ya pagó el
  plazo de la lectura y no espera otro por la escritura. Si no hay un lugar libre ya mismo, la
  escritura se descarta (`cache_escritura_descartada`), sin encolarse. Si tenía el permiso de
  prueba del corte, lo devuelve. El write-through después de un cambio sí espera, hasta el plazo,
  para que la consulta siguiente ya vea el cambio.

### D10. Escritura ordenada entre refrescos concurrentes

Dos refrescos del mismo evento, o un refresco y una consulta sin copia, pueden terminar en otro
orden que el de sus lecturas de la base. Sin control, el que leyó antes puede pisar una copia más
nueva y dejarla vieja hasta 5 s.

- Quien escribe la copia toma la marca `time.time_ns()` **antes** de leer la base y la pasa a
  `escribir(inventario, leido_en)`. Como la lectura abre su snapshot después de tomar la marca, una
  marca más nueva ve todos los commits que veía una más vieja.
- La copia se guarda como hash: `d` con el JSON y `v` con la marca en 20 dígitos (se comparan como
  texto, sin perder precisión en Lua). El script de escritura no hace nada si la marca guardada es
  mayor; si no, escribe `d` y `v` y pone `EXPIRE 5`.
- Una clave de otro tipo (por ejemplo, una copia `string` de la versión anterior) se trata como
  ausente: la lectura cuenta un fallo y la escritura la reemplaza.
- Las marcas vienen del reloj de cada proceso. Con un proceso de sales por máquina alcanza; con
  réplicas en varias máquinas, un desfase de reloj puede dejar una copia vieja hasta 5 s, igual que
  sin este control.

### D11. Corte propio, con una sola prueba a la vez

Reemplaza a `pybreaker` en la caché (`CorteDeCache`, en `infrastructure/cache_inventario.py`). El
estado vive en memoria y un lock protege solo los cambios de estado, nunca la llamada a Redis.

- **Cerrado:** las operaciones corren en paralelo. Cada falla suma 1; un éxito vuelve a 0. A las
  5 fallas seguidas se abre.
- **Abierto:** durante 10 s ninguna operación toca Redis ni el pool; siguen con la base sin contar
  un error nuevo.
- **Prueba:** pasados los 10 s, **una sola** operación toma el permiso de prueba y las demás siguen
  con la base mientras tanto. Si la prueba anda, el corte se cierra; si falla, se abre otros 10 s.
- Reloj inyectable (monótono por defecto), para probar el corte sin esperar.
- La falla que abre el corte se cuenta y se loguea como las demás.

### D4. `a_la_venta` siempre con la hora actual

`InventarioDeEvento.a_la_venta(ahora)` ya es una función pura del agregado. Como la copia guarda el
agregado y no el resultado, `ConsultarDisponibilidad` lo calcula igual que hoy. No hace falta
tocar el dominio.

### D5. Interruptor y configuración

`SalesSettings` suma dos variables:

| Variable | Tipo | Defecto | Validación |
|---|---|---|---|
| `SALES_CACHE_HABILITADA` | `_bool` | `true` | valor inválido → `SettingsError` |
| `CACHE_TIMEOUT_SEGUNDOS` | `_positivo` | `0.5` | número mayor que 0 |

- `Container.cache_redis`, una `cached_property`, arma siempre `CacheDeInventarioRedis` con su
  cliente propio: las estadísticas leen sus contadores aunque la caché esté apagada.
- `Container.cache_inventario`, otra `cached_property`, devuelve `cache_redis` si la caché está
  encendida, y `SinCache` con un `log.warning("cache_deshabilitada")` si está apagada. El aviso se
  loguea la primera vez que un caso de uso pide la caché.
- El `docker-compose.yml` le pasa a sales `SALES_CACHE_HABILITADA` y `CACHE_TIMEOUT_SEGUNDOS`, para
  apagarla en local sin editar el archivo.
- En los tests unitarios, un fixture de `tests/conftest.py` deja la caché del contenedor en
  `SinCache` (no hay Redis); los que prueban el contenedor la piden con `@pytest.mark.cache_real`.
- Los constructores del contenedor (`reservar`, `vencer_reservas`, `consultar_pagos_en_curso`,
  `actualizar_compra`, `sincronizar_catalogo`) y los dos llamados directos de la presentación
  (`SincronizarInventario` en la API y `ConsultarDisponibilidad` en la API y la página) reciben
  `c.cache_inventario`.
- Se agrega `Container.consultar_disponibilidad`, para que la página y la API no armen el caso de
  uso por su cuenta.

### D6. Endpoint de estadísticas

- **Ruta:** `GET /api/v1/cache/estadisticas`, en un router nuevo
  (`presentation/api/cache.py`), con tag `cache` y montado en `create_app`.
- **Roles:** `require_roles("admin", "sales:admin", "sales:stats_reader", servicios=True)`. Sin
  token responde 401; un usuario o servicio sin esos roles, 403.
- **Respuesta 200** (`EstadisticasCacheOut`):

  ```json
  {
    "servicio": "sales",
    "habilitada": true,
    "errores": 0,
    "datos": {
      "disponibilidad": {"aciertos": 930, "fallos": 70, "tasa_aciertos": 0.93}
    }
  }
  ```

- **Casos especiales:**
  - `tasa_aciertos` es `null` si `aciertos + fallos == 0`.
  - Si Redis no responde, `aciertos`, `fallos` y `tasa_aciertos` son `null` y `errores` incluye
    esa falla.
  - Con la caché apagada, los contadores se leen igual: si Redis responde, muestran lo acumulado.
- **Errores documentados:** 401 y 403 (`AUTH_RESPONSES`). No hay 5xx propio: una falla de Redis se
  informa adentro de la respuesta.
- `errores` cuenta **el proceso que responde**. Con varios workers, cada uno tiene su número. El
  compose levanta un solo proceso de backend por servicio, así que alcanza para el stress test.

```
Cliente            API sales              ConsultarDisponibilidad        Redis           Base
  |  GET availability  |                          |                        |               |
  |------------------->|  ejecutar(evento)        |                        |               |
  |                    |------------------------->|  EVAL get+INCR         |               |
  |                    |                          |----------------------->|               |
  |                    |                          |<----- copia o nil -----|               |
  |                    |                          |  (nil) obtener(evento) |               |
  |                    |                          |--------------------------------------->|
  |                    |                          |  SET copia EX 5        |               |
  |                    |                          |----------------------->|               |
  |                    |                          |  a_la_venta(ahora)     |               |
  |  200 no-store      |<-------------------------|                        |               |
  |<-------------------|                          |                        |               |

ReservarEntradas: locks Redis -> transaccion (FOR UPDATE, apartar, outbox) -> COMMIT
                  -> RefrescarDisponibilidad: obtener(evento) de la base -> SET copia EX 5
                  -> suelta locks -> responde
```

### D7. Concurrencia e idempotencia

- **Reservas:** no cambian. Siguen con locks rápidos en Redis, el advisory lock del evento, los
  asientos `FOR UPDATE`, el cupo con `UPDATE` condicional y la idempotencia por `(dueño, clave)`.
- **La copia no participa en ninguna decisión.**
- **Dos refrescos simultáneos del mismo evento:** cada uno lee la base después de su propio commit.
  La escritura ordenada (D10) descarta la del que leyó antes si llega después.
- **El refresco nunca cambia el resultado de la operación:** corre después del commit, tarda como
  máximo el plazo de la caché más una lectura de la base, y cualquier error queda en el log
  (`cache_refresco_fallido` o `cache_no_disponible`).
- **Reintento idempotente de una reserva:** devuelve la original sin refrescar, porque no hubo
  cambio.

### D8. Compose y entorno local

- No hay contenedores, puertos ni healthchecks nuevos. Sales usa el `redis` del compose con su
  `REDIS_URL` actual.
- Sin las variables en el compose, sales usa los valores por defecto: caché encendida y 0.5 s.
- Para probar la caché apagada en local, se agrega `SALES_CACHE_HABILITADA: "false"` en un
  override o se exporta antes de `docker compose up`. El issue 01 las agrega de forma permanente.

## Risks / Trade-offs

- [Dos escrituras solapadas dejan una copia vieja] → La escritura ordenada (D10) lo evita dentro de
  un proceso. Con relojes desfasados entre réplicas, se corrige en 5 s como máximo. Nunca permite una
  doble venta (D7).
- [Con Redis colgado, hasta 8 hilos quedan ocupados unos segundos] → Están acotados por el
  semáforo y el pool de conexiones (D9); el corte se abre a las 5 fallas y deja de mandar trabajo.
- [Pendiente fuera de este change: los otros clientes de Redis de sales] → Los locks rápidos de las
  reservas y los límites de invitados y de "Ver mi compra" usan `crear_cliente_redis` con timeouts
  de socket de 0,2 s, que tampoco cubren la resolución del nombre: con el contenedor de Redis
  detenido, cada reserva espera unos 4 s por cada operación que resuelve el nombre antes de seguir
  sin locks ni límites. Medido con Docker: una reserva de invitado tardó 12,2 s (la caché aporta
  como máximo 0,5 s de eso). Además, los breakers de catalog y payments usan `pybreaker`, que hace sus llamadas de a
  una por proceso. Queda para un change aparte de resiliencia de las conexiones a Redis en sales;
  este change no los modifica.
- [Un caso de uso nuevo que cambie el inventario y no refresque la copia] → La tabla de Context y
  un comentario en el puerto los nombran. Las pruebas de integración cubren los seis casos.
- [El costo del refresco: cada cambio vuelve a leer el agregado completo] → Es una lectura por
  cambio, frente a una por vista. En una venta disputada hay muchas más vistas que reservas. La
  tarea de vencimiento refresca una vez por reserva vencida: si un lote vence muchas reservas del
  mismo evento, se repiten lecturas. Se acepta por ahora y se mide en el stress test.
- [Valores grandes, de hasta 200 KB, en eventos de 3.000 butacas] → Están dentro de los 512 MB del
  ADR. El GET tarda unos pocos milisegundos, lejos del timeout de 0.5 s.
- [Contadores sin TTL] → Son dos claves de tamaño fijo, una excepción acotada a la regla del ADR.
- [`errores` por proceso] → Se documenta. Alcanza con un proceso por servicio.

## Migration Plan

1. Se despliega sales con la caché encendida por defecto. No hay migraciones.
2. Las copias se crean con la primera consulta de cada evento.
3. **Rollback:** `SALES_CACHE_HABILITADA=false` y reiniciar sales, o revertir el merge. Las claves
   `sales:cache:disponibilidad:*` vencen solas en 5 s. Los contadores se pueden borrar con
   `DEL sales:cache:stats:disponibilidad:aciertos sales:cache:stats:disponibilidad:fallos`.
