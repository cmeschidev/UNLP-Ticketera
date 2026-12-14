# Proposal

## Why

El stress test necesita que muchos usuarios simulados inicien sesión a la vez, y toda la carga sale de
la misma IP (el contenedor de Locust). Hoy identity limita el login a 30 intentos por minuto por IP, y
ese valor está fijo en el código (`RedisRateLimiter`): con más de 30 logins por minuto, el resto
recibe 429 y la corrida mide el límite en lugar del sistema. Es el primer bloqueo del simulador
(`.scratch/simulador-stress/spec.md`).

Corresponde a la **Etapa II**: prepara el stress test, que el proyecto presenta en esa etapa.
`docs/requerimientos.pdf` lo pide en la Etapa III, en el ítem "stress test".

## What Changes

- Los cuatro valores del límite de login se leen de variables de entorno. Si no se definen, valen lo
  mismo que hoy:
  - `LOGIN_INTENTOS_POR_IP` (30) y `LOGIN_VENTANA_IP_SEGUNDOS` (60): todos los intentos de una IP;
  - `LOGIN_FALLOS_POR_EMAIL` (5) y `LOGIN_VENTANA_EMAIL_SEGUNDOS` (900): los fallidos de un email.
- Un valor inválido (no entero, cero o negativo) impide arrancar, con un mensaje que nombra la
  variable. No hay forma de apagar el límite: para una carga grande se sube el valor.
- `docker-compose.yml` y `.env.example` exponen las cuatro variables con los valores actuales, y el
  README de identity las documenta.
- Los límites de los tokens de servicio y de la recuperación de contraseña no cambian y siguen fijos.

## Capabilities

### New Capabilities

_Ninguna._

### Modified Capabilities

- `identity/sessions`: el requisito "Límite de intentos de login" pasa a tener valores
  configurables, con los actuales por defecto, y suma la validación de la configuración.

## Impact

- **Código de identity:** `settings.py` (cuatro valores y su validación) y `container.py` (se los pasa
  a `RedisRateLimiter`, que ya acepta esos parámetros). No cambian ni los casos de uso ni las claves
  de Redis (ADR-0004).
- **Configuración:** `docker-compose.yml`, `.env.example` y `services/identity/README.md`.
- **Contratos:** ninguno. Las respuestas siguen siendo las mismas (429 con `Retry-After`) y los
  valores por defecto no cambian.
- **Riesgo:** un valor alto en un entorno expuesto debilita la protección contra fuerza bruta. Por eso
  no se puede apagar, el compose deja los valores actuales y los de stress test se definen solo en el
  entorno aparte del simulador.
- **Rollback:** revertir el commit. Sin las variables, el comportamiento es el de hoy, y no hay
  migraciones ni datos.
