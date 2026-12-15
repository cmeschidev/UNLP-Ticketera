# Proposal

## Why

Revisando Redis con Redis Insight aparecieron tres cosas de notifications que confunden o acumulan
datos sin uso:

- `notifications.cola` tiene el formato de un stream de eventos de dominio (`<servicio>.<agregado>`),
  pero es una señal interna para despertar a los workers.
- El simulador de SMS guarda su bandeja y sus fallas en `notifications:fake-sms:*`, en inglés y con
  guion.
- El consumidor crea al arrancar el grupo y el stream `sales.cortesia`, un evento que sales recién
  publicará en la Etapa III. Además, cada reinicio deja registrado un consumidor nuevo
  (`<host>-<pid>`) en el grupo: ya hay 18.

ADR-0004 (`docs/adr/0004-nombres-de-claves-en-redis.md`, en revisión en platform) fija la convención
y la regla de no crear nada antes de su etapa. Es el issue 02 de `.scratch/nombres-en-redis` (en la
rama de documentación de platform).

## What Changes

- El aviso de encolado pasa a `notifications:cola`.
- El simulador de SMS guarda en `notifications:simulador_de_sms:bandeja` y `:fallas`. Las rutas
  (`/fake-sms`, `/fake-sms/api`), la variable `NOTIFICATIONS_SMS_SIMULADOR` y el módulo `fake_sms`
  no cambian.
- Los streams de la Etapa III (hoy, `sales.cortesia`) no se crean ni se leen salvo con
  `NOTIFICATIONS_CONSUMIR_ETAPA_III=true`, que queda apagada por defecto. La regla, la plantilla y
  sus tests no cambian. Sin streams que leer, el consumidor espera sin tocar Redis.
- Al crear los grupos, el consumidor borra los consumidores de reinicios anteriores que no tienen
  mensajes pendientes y no leen hace más de `NOTIFICATIONS_RECLAMO_SEGUNDOS`.

## Etapa y requisitos

Etapa II: orden de Redis. No cambia ningún requisito de `docs/requerimientos.pdf`. Las cortesías son
alcance adicional de la Etapa III (`.scratch/entradas-de-cortesia`, PR #217).

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `notifications/event-notifications`: streams que se leen según la etapa y limpieza de
  consumidores.
- `notifications/delivery`: nombre del stream del aviso de encolado.

## Impact

- `notifications/infrastructure/cola.py`, `consumidor.py`, `fake_sms/bandeja.py`,
  `domain/eventos.py`, `settings.py`, `container.py`, el README del servicio, el `README.md` raíz
  (paso de prueba de la cortesía) y `docker-compose.yml`.
- Al desplegar, el aviso pendiente en `notifications.cola` se pierde: el worker entrega igual por
  sondeo. La bandeja y las fallas del simulador de SMS vuelven a vacías; se vaciaban igual al
  arrancar. Las claves viejas y el stream `sales.cortesia` existente se borran a mano.
