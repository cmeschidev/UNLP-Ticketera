# Spec: nombres y vida de las claves en Redis

Status: done

Etapa II. Surge de revisar Redis con Redis Insight el 2026-12-13, durante el change de la caché de
sales. La decisión está en [ADR-0004](../../docs/adr/0004-nombres-de-claves-en-redis.md), que está en
estado propuesta hasta que el equipo la revise, y la explicación para el equipo en
[`docs/redis.md`](../../docs/redis.md).

## Problem Statement

Los servicios comparten un solo Redis y cada uno nombró sus claves a su manera. Hay streams de
eventos con punto (`payments.pago`) y con dos puntos (`identity:events:usuario`), una señal interna
de notifications que parece un evento (`notifications.cola`) y abreviaturas en inglés (`fakegw`,
`fake-sms`). Además, algunos streams crecen sin tope: `identity:events:usuario` no tiene ningún
consumidor y acumula mensajes, y notifications ya crea el grupo de `sales.cortesia`, un evento de la
Etapa III. Quien abre Redis por primera vez no distingue qué es un contrato entre servicios, qué es
interno y qué sobra.

## Solution

El separador dice quién lee la clave: punto para los streams de eventos de dominio
(`<servicio>.<agregado>`) y dos puntos para las claves internas (`<servicio>:<componente>:...`), con
palabras en español. Toda clave temporal vence, todo stream tiene tope y nada se crea antes de su
etapa. Cada servicio renombra lo suyo en un issue chico e independiente.

## User Stories

1. Como integrante del equipo, quiero que el nombre de una clave me diga si es un contrato entre servicios o algo interno, para saber si puedo tocarla.
2. Como integrante del equipo, quiero que Redis no acumule datos sin uso, para que lo que veo en Redis Insight sea lo que el sistema usa.
3. Como integrante del equipo, quiero una explicación de qué guarda Redis y cómo mirarlo, para revisar el sistema en local sin preguntar.

## Implementation Decisions

- Las reglas y la tabla de qué cambia están en ADR-0004.
- Cada issue renombra claves en el código, los tests, las specs de OpenSpec y el `README.md` que las
  mencionen, y no cambia comportamiento.
- Un stream con consumidores se renombra con `RENAME` en Redis en el mismo despliegue, para no
  perder mensajes ni grupos. En local alcanza con `docker compose down -v` o con borrar la clave vieja.
- Los streams se acotan con `MAXLEN ~ 10000` al publicar desde el outbox.

## Issues

| # | Issue | Servicio | Estado |
|---|---|---|---|
| 01 | [Streams de identity con punto y con tope](issues/01-identity-streams.md) | identity | done (#222) |
| 02 | [Claves internas de notifications](issues/02-notifications-claves.md) | notifications | done (#221) |
| 03 | [Simulador de pagos y tope del stream de payments](issues/03-payments-simulador.md) | payments | done (#220) |

Sales no tiene issue: los contadores de la caché ya se llaman `aciertos` y `fallos` en el change
`etapa2-sales-cache-disponibilidad`, y el resto de sus claves cumple.

## Testing Decisions

- Los tests existentes que nombran las claves se actualizan con el nombre nuevo.
- Con el sistema levantado, `redis-cli --scan` no muestra ninguna clave de la columna "Hoy" de
  ADR-0004.

## Out of Scope

- Los nombres de los roles (`sales:inventario`, `payments:client`): se parecen a una clave, pero son
  permisos de identity, no claves de Redis.
- Las claves de los advisory locks de PostgreSQL en sales (`sales:inventario:`, `sales:reserva:`):
  no viven en Redis.
- Un Redis dedicado a la caché (ADR-0003, mejora para producción).

## Comments

- 2026-12-13: creado a partir de la revisión de Redis con el usuario. needs-triage hasta que el
  equipo revise ADR-0004.
- 2026-12-13: done. ADR-0004 aceptado y los issues 01, 02 y 03 hechos en los PRs #222, #221 y #220.
