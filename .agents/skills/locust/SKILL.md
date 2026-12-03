---
name: locust
description: Escribe, ejecuta y revisa pruebas de carga con Locust para tiketeAR (simulador y stress test de la Etapa III) - locustfiles, perfiles de carga, competencia por las mismas butacas, umbrales y lectura de resultados. Usar cuando el usuario mencione Locust, locustfile, stress test, prueba de carga, simulador de carga, usuarios simulados o sobreventa bajo concurrencia.
metadata:
  author: tiketeAR
  version: "1.0"
---

Guía para las pruebas de carga de tiketeAR. Qué hay que construir lo define
`.scratch/simulador-stress/spec.md`, o la spec de `openspec/specs/` cuando exista; si difiere de este
skill, vale la spec. Los contratos de las APIs se leen del OpenAPI y del README de cada servicio, no de
la memoria.

## Reglas

- **Nunca contra el entorno de trabajo** ni de demo. Va en un proyecto de compose propio, con otros
  volúmenes y puertos. Antes de correr, verificar a qué proyecto pertenecen los puertos con
  `docker compose ls` y `docker ps`, y pedir confirmación del destino. `docker compose down -v` se usa
  solo con el nombre del proyecto de la prueba (`-p <proyecto>`).
- **Solo APIs públicas:** sin escribir en las bases ni en Redis, ni siquiera para limpiar.
- **URLs y credenciales por variables de entorno, sin valores por defecto** para las URLs: sin destino
  explícito, la corrida no arranca. Nada de secretos en el repo ni en los informes.
- **Todo lo creado lleva el id de la corrida**, con emails `sim-<corrida>-<n>@example.com` (dominio
  reservado).
- Los umbrales y la carga los define el usuario. No bajar un umbral para que la corrida pase.

## Comportamiento de Locust que hay que conocer

Comprobado con Locust 2.47:

| Tema | Comportamiento |
|---|---|
| Estados 4xx y 5xx | Cuentan como falla solos, también con `catch_response=True` si no se los marca |
| `catch_response=True` | Hace falta para validar el cuerpo o para aceptar un 4xx con `r.success()`. `r.success()` acepta también un 500: llamarlo solo después de mirar estado y código |
| Código de salida | 1 si falló **un solo** request. Con umbrales, asignar siempre `environment.process_exit_code`, 0 o 1, en `quitting` |
| Orden al terminar | `test_stopping` → `on_stop` de cada usuario → `test_stop` → `quitting`. Los chequeos finales van en `quitting` |
| `--stop-timeout` | Darlo siempre: es el tiempo que tiene cada usuario para terminar su tarea y su `on_stop` |
| `LoadTestShape` | Ignora `-u`, `-r` y `-t`. Definir una sola por locustfile |
| `--processes` | No funciona en Windows: usar WSL o el contenedor |

Según la documentación de Locust:

- `constant_throughput(n)` es por usuario y no fija el total: si el sistema responde más lento, el ritmo
  baja (modelo cerrado).
- `self.client` acepta URLs absolutas, así un usuario habla con varios servicios. Dar siempre `name=`.
- Los usuarios son greenlets: el estado propio va en `self`, y las tareas no usan `asyncio` ni clientes
  async. Con varios procesos, las variables globales son por worker: los resultados de los chequeos se
  mandan al master con `environment.runner.send_message`.

## Qué cuenta como falla en tiketeAR

| Respuesta | Tratamiento |
|---|---|
| 409 `SEATS_NOT_AVAILABLE` o `INSUFFICIENT_CAPACITY` al reservar | Esperado: es la competencia funcionando. Éxito, con nombre propio en las estadísticas (`... [409 esperado]`) |
| 409 con otro código | Falla |
| 503 `RESERVATION_BUSY` o `PAYMENTS_UNAVAILABLE` | Falla para los umbrales. Se reintenta después de `Retry-After`, con la misma `Idempotency-Key` |
| 429 del login | Falla del escenario: la tasa de arranque supera el límite |
| 401 en medio de la corrida | Falla del escenario: falta renovar el token |
| Timeout o conexión cortada | Falla. El resultado es desconocido: repetir con la misma `Idempotency-Key` |

Un error se registra y la corrida sigue; `StopUser` solo si el usuario no puede continuar.

## Límites del sistema que condicionan el escenario

Salen del código al 2026-11-24. Verificarlos antes de diseñar un escenario.

- **Login: 30 intentos por minuto y por IP**, con o sin éxito, y 5 fallidos por email cada 15 minutos.
  Toda la carga sale de una IP, así que los usuarios se suman a `-r 0.4` como máximo (24 por minuto):
  200 usuarios tardan más de 8 minutos en entrar. Las mediciones empiezan después, con
  `--reset-stats`. Si hace falta más, es una decisión para plantearle al usuario, no algo para esquivar.
- **Tokens de servicio:** también 30 pedidos por minuto y por IP. Se pide uno por proceso y se reusa
  hasta que vence (5 minutos); nunca uno por usuario simulado.
- **Token de usuario:** vence a los 15 minutos. En corridas más largas, renovarlo con
  `POST /api/v1/auth/refresh`, que usa la cookie que el cliente guardó en el login.
- **Reservas:** vencen a los 10 minutos (`RESERVA_TTL_MINUTOS`), con hasta 10 entradas cada una. Una
  corrida más larga ve butacas que vuelven a estar disponibles, y es correcto.
- **`Idempotency-Key`:** un UUID nuevo por intento lógico, y el mismo en sus reintentos.
- **Roles:** reservar exige `customer`. Asignar `event_owner` requiere una cuenta administradora del
  entorno de prueba.
- **Pagos:** payments no tiene una API para elegir el gateway e iniciar el cobro; hoy solo se hace desde
  la página de checkout. Hasta que exista, el escenario llega a la orden y su `checkout_url`. Una vez
  iniciado, el cobro se resuelve con `POST /fake-gw/<gw>/api/cobros/<ref>/resolver-automatico`: los
  montos en `.13` se rechazan, en `.99` quedan pendientes y el resto se aprueba.
- **Confirmación asíncrona:** después de pagar, consultar `GET /api/v1/orders/{id}` hasta `PAGADA`, con
  un máximo de espera, y medir esa espera aparte.

## Pasos

1. **Definir** el objetivo (carga, pico, resistencia o competencia), el perfil, la duración y los
   umbrales. Preguntar solo lo que no está en la spec.
2. **Escribir** a partir de [`assets/locustfile.py`](assets/locustfile.py): registro, login, competencia
   por butacas, 409 esperados, verificación de sobreventa y umbrales, para un solo proceso. Si crece,
   separar un archivo por tipo de usuario y dejar el `locustfile.py` solo con los imports.
3. **Probar sin Docker** contra un servidor HTTP falso: el caso bueno, uno donde el falso vende dos veces
   la misma butaca (**la corrida tiene que fallar**) y uno con el servicio caído. Un verificador que
   nunca falló no está probado.
4. **Humo** contra el entorno separado: pocos usuarios, un minuto.
5. **Correr** con los parámetros definidos, sin interfaz y guardando los informes:

   ```bash
   locust -f locustfile.py --headless -u 200 -r 0.4 -t 25m --reset-stats --stop-timeout 30 \
     --csv salida/<corrida> --html salida/<corrida>.html
   ```

   Los informes no se versionan; los resultados se resumen en la documentación de la etapa.
6. **Informar:** parámetros, id de corrida, commit probado, requests por segundo, p50/p95/p99 por
   operación, errores por código, 409 esperados, umbrales y resultado de la sobreventa. Separar lo
   medido de las hipótesis sobre la causa.

## Verificar la sobreventa

Es el chequeo principal: una corrida rápida y sin errores que vendió dos veces es una corrida fallida.

- **Butacas:** ninguna se reserva otra vez antes de vencer, y ninguna aparece en dos entradas `VALIDO`.
  Cada usuario consulta las suyas en `GET /api/v1/tickets` en `on_stop`, con su propio token: volver a
  loguear a todos al final choca con el límite.
- **Sectores generales:** las entradas emitidas más las reservas vigentes no superan la `capacidad` de
  `GET /api/v1/events/{id}/availability`. La plantilla no lo cubre.
- Si a un usuario no se lo pudo verificar, o no hubo ninguna reserva, la corrida **no** cumple.
- `GET /api/v1/tickets` devuelve hasta 200 entradas: un usuario no debe comprar más.
- Sin competencia no hay prueba: si no hubo ningún 409 esperado, concentrar la carga en menos butacas.

## Antes de confiar en un número

- **¿Se saturó el generador?** Si el log avisa CPU alta, las latencias no valen: más workers, o
  `FastHttpUser` (no usa `requests`; revisar cookies y sesiones).
- **¿Generador y sistema en la misma máquina?** Decirlo en el informe: compiten por CPU.
- **¿Quedaron datos de otra corrida?** Entre corridas comparables, resetear el entorno de prueba.
- **Promedios:** no usarlos como umbral; usar percentiles por operación.
