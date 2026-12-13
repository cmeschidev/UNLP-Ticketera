# Redis en tiketeAR

Qué guarda Redis, cómo leer el nombre de cada clave y cómo mirarlo en local. La convención de
nombres está decidida en [ADR-0004](adr/0004-nombres-de-claves-en-redis.md) y la caché en
[ADR-0003](adr/0003-estrategia-de-cache.md).

## Para qué se usa

Hay un solo Redis, el del `docker-compose.yml`, y lo comparten todos los servicios. Cada uno lo usa
para cosas distintas:

| Uso | Qué es | Ejemplo | ¿Vence sola? |
|---|---|---|---|
| Eventos de dominio | Novedades de algo que ya pasó, para otros servicios | `payments.pago` | no; tope con `MAXLEN` |
| Caché | Copias de lecturas frecuentes | `sales:cache:disponibilidad:e-1` | sí, TTL de segundos |
| Estadísticas de la caché | Contadores de aciertos y fallos | `sales:cache:stats:disponibilidad:aciertos` | no; tamaño fijo |
| Locks | Una butaca o un sector tomado mientras se reserva | `sales:lock:asiento:<id>` | sí |
| Límites de pedidos | Cuántos intentos hizo alguien en una ventana | `sales:ratelimit:invitado:...` | sí |
| Circuit breakers | Si un servicio externo está fallando | `sales:breaker:catalog:pybreaker:state` | no; tamaño fijo |
| Simuladores | Configuración de fallas de las pasarelas y del SMS simulados | `payments:fakegw:modo:fallas` (pasa a `payments:simulador_de_pagos:...`) | no |

## Cómo leer un nombre

El separador dice quién lee la clave. Algunas claves todavía no siguen esta regla; la tabla de
ADR-0004 dice cuáles cambian.

**Con dos puntos: clave interna de un servicio.** Se lee de lo general a lo particular:

```
sales  :  breaker  :  catalog
  |          |           |
dueño     para qué    hacia quién
```

`sales:breaker:catalog` es "el circuit breaker que usa sales para sus llamadas a catalog". Solo
sales la lee y la escribe.

**Con punto: stream de eventos de dominio.** Es un contrato entre servicios:

```
payments . pago             <- stream: quién publica y sobre qué
payments . pago . aprobado  <- tipo de evento que viaja adentro: qué pasó
```

## Eventos de dominio y streams

Un **evento de dominio** es la novedad de algo que ya pasó en el negocio: "se aprobó un pago", "se
emitió una cortesía", "cambió un usuario". Se nombra en pasado. El servicio que lo publica no espera
respuesta: avisa, y el que quiera enterarse lo lee cuando puede.

```
 payments                     Redis (stream "payments.pago")              otro servicio
 aprueba un pago --publica-->  [evento 1][evento 2][evento 3] ...  <--lee--  reacciona
                               (lista ordenada que Redis guarda)
```

- **No es un websocket.** Un websocket une el servidor con el navegador y, si nadie escucha, el dato
  se pierde. Un stream une servicios del backend y guarda los mensajes: si el consumidor está caído,
  los lee al volver.
- **Grupo de consumidores:** cada servicio que lee un stream crea su grupo, y Redis recuerda hasta
  dónde leyó cada grupo. Un stream sin grupos acumula mensajes que nadie usa.
- **Outbox:** el servicio guarda el evento en su base en la misma transacción que el cambio, y una
  tarea lo publica en el stream después. Por eso la fuente durable es la base, y el stream puede
  tener un tope.

## Mirar Redis en local

Con el sistema levantado (`docker compose up`), Redis está publicado en el puerto 6379 de la
máquina.

- **Desde una herramienta gráfica** (Redis Insight, Another Redis Desktop Manager): host
  `127.0.0.1`, puerto `6379` (o `REDIS_PORT`), sin usuario ni contraseña, base `0`. La URL
  `redis://redis:6379/0` que aparece en el compose solo funciona entre contenedores: `redis` es un
  nombre de la red interna de Docker. Si la herramienta corre dentro de Docker, usar
  `host.docker.internal`.
- **Vista de árbol:** agrupa por `:`, así que cada servicio queda en su carpeta y los streams, con
  punto, en la raíz.
- **Filtros útiles:** `sales:cache:*` para la caché de sales, `sales:*` para todo lo de sales.
- **Desde la terminal:**

  ```bash
  docker compose exec redis redis-cli --scan --pattern 'sales:*'
  docker compose exec redis redis-cli HGETALL sales:cache:disponibilidad:e-1
  docker compose exec redis redis-cli XRANGE payments.pago - +
  ```

Las copias de la disponibilidad duran 5 s: hay que refrescar la vista justo después de consultar
el evento.

## Qué no borrar

No usar `FLUSHDB` ni "borrar todo": se pierden los streams con sus grupos y los servicios dejan de
recibir eventos. Se pueden borrar sin consecuencias las copias de caché (vencen solas), los
contadores de estadísticas (se reinician en cero) y el estado de los breakers (se recrea cerrado en
la próxima llamada). La configuración de los simuladores vuelve a los valores por defecto si se
borra.
