# ADR-0004 — Nombres y vida de las claves en Redis

- **Estado:** aceptada
- **Fecha:** 2026-12-13
- **Spec:** [`nombres-en-redis`](../../.scratch/nombres-en-redis/spec.md)
- **Explicación para el equipo:** [`docs/redis.md`](../redis.md)

Todos los servicios comparten un solo Redis, y cada uno fue nombrando sus claves a su manera: hay
streams con punto (`payments.pago`) y con dos puntos (`identity:events:usuario`), una señal interna
que parece un evento (`notifications.cola`) y abreviaturas en inglés (`fakegw`). Decidimos que **el
separador dice quién lee la clave**: con punto, los **streams de eventos de dominio**, que son un
contrato entre servicios; con dos puntos, las **claves internas** de un servicio, que nadie más
toca. Así, en una herramienta como Redis Insight, lo que queda en la raíz es lo público y cada
carpeta de servicio es lo privado de ese servicio.

## Reglas

- **Streams de eventos de dominio:** `<servicio>.<agregado>`, en singular. Los tipos de evento que
  viajan adentro agregan el hecho en participio: `<servicio>.<agregado>.<hecho>`, por ejemplo
  `payments.pago.aprobado` en el stream `payments.pago`.
- **Claves internas:** `<servicio>:<componente>:<detalle>...`, de lo general a lo particular. Por
  ejemplo `sales:cache:disponibilidad:<evento>`, `sales:lock:asiento:<id>` o
  `payments:breaker:mercadopago`.
- **Palabras:** en español y en `snake_case` dentro de cada parte (`simulador_de_pagos`,
  `solicitud_rol`), sin abreviaturas. Se exceptúan los sufijos que agrega una librería, como
  `:pybreaker:state`.
- **Vida acotada:** toda clave interna temporal tiene TTL (caché, locks, límites). Todo stream
  tiene un tope con `MAXLEN ~`: 10.000 mensajes los de eventos de dominio y 1.000 la señal interna
  `notifications:cola`. La fuente durable de un evento es el outbox de la base, no Redis.
  Los contadores y el estado de los breakers son las únicas claves sin TTL, porque su tamaño es fijo.
- **Nada antes de tiempo:** un servicio no crea streams ni grupos para eventos de una etapa que
  todavía no empezó. Por ejemplo, el grupo de notifications sobre `sales.cortesia` espera a la
  Etapa III, cuando sales publique cortesías.

## Qué cambia

| Antes | Ahora | Dueño (PR) |
|---|---|---|
| `identity:events:usuario` | `identity.usuario` | identity (#222) |
| `identity:events:solicitud_rol` | `identity.solicitud_rol` | identity (#222) |
| `notifications.cola` (señal interna, no es un evento) | `notifications:cola` | notifications (#221) |
| `notifications:fake-sms:bandeja` y `:fallas` | `notifications:simulador_de_sms:bandeja` y `:fallas` | notifications (#221) |
| `payments:fakegw:<pasarela>:fallas` | `payments:simulador_de_pagos:<pasarela>:fallas` | payments (#220) |
| `sales:cache:stats:disponibilidad:hit` y `:miss` | `...:aciertos` y `...:fallos` | sales (#219) |
| Streams `identity.*` y `payments.pago` sin tope | con `MAXLEN ~ 10000` | identity (#222), payments (#220) |
| Grupo `notifications` sobre `sales.cortesia`, creado de entrada | se crea en la Etapa III | notifications (#221) |

Ya cumplen y no cambian: `payments.pago`, `sales.cortesia`, los breakers
(`<servicio>:breaker:<destino>`), los locks y límites de sales e identity y las claves de caché.

## Considered Options

- **Todo con dos puntos, también los streams:** es la costumbre más común en Redis, pero los tipos
  de evento ya usan punto (`payments.pago.aprobado`) y el stream quedaría con otro formato que su
  propio evento. Además se perdería la distinción entre lo público y lo privado. Descartada.
- **Un prefijo común para los streams (`eventos:payments:pago`):** los agrupa en una carpeta, pero
  agrega un nivel que no dice nada que el punto no diga ya. Descartada.
- **No renombrar y solo documentar:** no cuesta nada, pero la mezcla confunde a quien mira Redis por
  primera vez, que es justamente lo que pasó. Se renombra ahora porque todavía no hay datos
  productivos ni consumidores externos.

## Consequences

- Renombrar un stream con consumidores obliga a renombrar la clave en Redis (`RENAME` conserva los
  mensajes y los grupos) en el mismo despliegue que el código. Los streams de identity no tienen
  consumidores, así que no lo necesitan.
- Un `MAXLEN` recorta también mensajes que un consumidor no leyó todavía. Con un tope de 10.000 y el
  outbox como fuente durable, solo importa si un consumidor queda caído mucho tiempo.
- Los nombres de los streams aparecen en el `README.md` raíz (pasos de prueba con `redis-cli`): cada
  issue los actualiza.
- Un Redis que ya tenía datos conserva las claves con los nombres anteriores: nadie las usa ni las
  borra, y como no tienen TTL quedarían para siempre. Se borran una vez, con los comandos de
  [`docs/redis.md`](../redis.md#claves-con-nombres-anteriores), o con `docker compose down -v`, que
  vacía todo el entorno.
