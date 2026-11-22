# Tasks

## 1. payments: dependencias y configuración

- [x] 1.1 Agregar `httpx`, `tenacity` y `pybreaker` a payments con `uv add` y verificar que `uv sync --locked` pasa y la imagen construye
- [x] 1.2 Extender `settings.py` con las variables del design (comisión, retención, vencimiento, orígenes de `return_url`, URLs públicas, secretos de webhooks, fallas iniciales, simulador) y validación que falla nombrando la variable; verificar con tests unitarios de defaults y de valores inválidos

## 2. payments: dominio

- [x] 2.1 Implementar `Dinero` (Decimal, 2 decimales, ARS, redondeo HALF_UP) y `PoliticaDeComision` → `ComisionAplicada`; verificar con tests de 10% sobre 15000.00, redondeo de 100.05 y comisión mayor que el monto
- [x] 2.2 Implementar el agregado `IntentoDePago` con `Cobro`, la máquina de estados (rechazo y abandono vuelven a `pendiente`, `aprobado` y `vencido` finales y excluyentes) y los eventos `PagoAprobado` / `PagoVencido`; verificar con tests de cada transición válida e inválida
- [x] 2.3 Implementar `Cuenta`, `Asiento` y `Transaccion` con la invariante debe = haber y las fábricas de transacción de pago, liberación y liquidación; verificar con tests de transacción desbalanceada y de los asientos del pago de 15000.00
- [x] 2.4 Implementar `RetencionDeEvento` (cálculo de `libera_en`, bloqueo, desbloqueo, cambio de fecha, liberación única) y `Liquidacion`; verificar con tests de cada regla, incluido 409 lógico sobre una retención liberada
- [x] 2.5 Definir los puertos (`GatewayDePago`, repositorios, reloj) y verificar con un test que `domain/` no importa Reflex, SQLModel, httpx ni Redis

## 3. payments: infraestructura de datos y eventos

- [x] 3.1 Crear los modelos de `intento_pago`, `cobro`, `idempotencia`, `notificacion_gateway`, `outbox`, `transaccion`, `asiento`, `retencion_evento`, `liquidacion`, `liquidacion_linea` y `fake_gw_cobro`, con sus unique y `CHECK`, y generar la migración con el trigger diferido de balance y su `downgrade`; verificar con un test de migraciones que crea y borra todo en el schema `payments` y que el trigger rechaza una transacción desbalanceada
- [x] 3.2 Implementar los repositorios SQL con `FOR UPDATE` para intentos, `ON CONFLICT DO NOTHING` para retenciones y cálculo de saldos por cuenta; verificar con tests de integración contra PostgreSQL
- [x] 3.3 Implementar el outbox y su relay al stream `payments.pago` (patrón de identity); verificar con tests de integración de publicación, Redis caído con publicación posterior y reenvío con el mismo `event_id`

## 4. payments: gateways simulados y resiliencia

- [x] 4.1 Implementar `payments/fake_gateways/`: API (`POST /api/cobros` con `X-Idempotency-Key`, `GET /api/cobros/{ref}`, `resolver-automatico` con montos mágicos) y estado en `fake_gw_cobro` para `mercadopago` y `modo`; verificar con tests de integración de creación idempotente, consulta y montos `.13` y `.99`
- [x] 4.2 Implementar el envío del webhook firmado de cada variante (formato y header propios) con reintentos del lado del gateway; verificar con tests de firma correcta de cada variante y de reintento ante 503
- [x] 4.3 Implementar las fallas inyectables en Redis (inicialización desde env sin pisar, lectura por request, fail-open si Redis falla); verificar con tests de caído (503), latencia, tasa de error y webhooks perdidos
- [x] 4.4 Implementar la página de pago `/fake-gw/<gateway>/pagar/{ref}` con "Aprobar", "Rechazar", "Dejar pendiente" y "Abandonar", con nombres "(simulado)" y la estética de tiketeAR; verificar con tests de página de cada acción y de acción repetida sin cambio
- [x] 4.5 Implementar los adaptadores `GatewayDePago` por HTTP (`httpx.Client`) y `GatewayResiliente` (timeouts, `tenacity` en consulta y en creación con la misma clave, `pybreaker` con `CircuitRedisStorage`, 4xx sin contar, fail-open si Redis falla); verificar con tests de error transitorio, timeout por latencia, apertura tras 5 fallas, llamada de prueba que cierra el circuito y aislamiento entre gateways

## 5. payments: aplicación

- [x] 5.1 Implementar `CrearIntentoDePago` y `ConsultarIntento` (validación, `return_url` permitida, comisión congelada, idempotencia por clave y por `orden_id`); verificar con tests unitarios de cada caso del spec `payment-intents`
- [x] 5.2 Implementar `IniciarCobro` (cobro con clave de idempotencia, doble clic con el mismo cobro, intento sigue `pendiente` si el gateway falla); verificar con tests unitarios con un gateway falso
- [x] 5.3 Implementar la transición de pago en una sola transacción: estado del intento, transacción del ledger, retención (creación o asiento en disponible si ya se liberó) y outbox; verificar con tests unitarios de aprobación, aprobación duplicada sin segundo asiento y fecha distinta con advertencia
- [x] 5.4 Implementar `ProcesarNotificacionGateway` (firma, registro, consulta al gateway antes del lock, transición según el gateway); verificar con tests de webhook que contradice al gateway, cobro desconocido y gateway sin respuesta (503)
- [x] 5.5 Implementar `ConciliarCobros` y `VencerIntentos` (consulta previa, espera de 30 min para pendientes en el gateway); verificar con tests de webhook perdido, intento sin pagar y aprobado justo a tiempo
- [x] 5.6 Implementar `LiberarFondos`, `AdministrarRetencion`, `GenerarLiquidaciones` (idempotente por clave, advisory lock por owner) y `ConsultarSaldoOwner`; verificar con tests unitarios de cada escenario del spec `ledger`

## 6. payments: presentación API

- [x] 6.1 Agregar los routers de intentos (`require_service("payments:client")`, `Idempotency-Key`, 400/401/403/409/422); verificar con tests de integración de cada respuesta y de 5 pedidos simultáneos con la misma clave que crean un solo intento
- [x] 6.2 Agregar el router de webhooks; verificar con tests de integración de firma válida, inválida, gateway desconocido, webhook repetido y 3 webhooks simultáneos que producen una sola transición y un solo evento
- [x] 6.3 Agregar los routers de retenciones, liquidaciones y saldo del owner con sus roles; verificar con tests de integración de cada endpoint, incluidos 403 por rol, 409 sobre retención liberada y dos liquidaciones simultáneas que liquidan una sola vez
- [x] 6.4 Documentar todos los endpoints en OpenAPI (summary, tags, response model, errores); verificar con el test de OpenAPI que los paths nuevos aparecen

## 7. payments: tareas periódicas

- [x] 7.1 Lanzar en el `lifespan` el relay, el vencimiento, la conciliación y la liberación con backoff y `SKIP LOCKED`; verificar con tests de integración de dos ejecuciones simultáneas de la liberación y del vencimiento que procesan cada fila una sola vez

## 8. payments: páginas

- [x] 8.1 Implementar `/checkout/[intento_id]` (sesión, solo el cliente de la orden, estados no pagables, gateways deshabilitados con circuito abierto, mensaje de falla al iniciar); verificar con tests de página de cada escenario del spec `checkout`
- [x] 8.2 Implementar `/checkout/[intento_id]/resultado` con actualización en segundo plano, reintento y regreso a la `return_url` con `intento_id` y `estado` (redirección automática a los 5 s si se aprobó); verificar con tests de página de aprobado, pendiente que se aprueba, rechazado y URL de regreso
- [x] 8.3 Implementar `/owner/saldo` para `event_owner`; verificar con tests de página de saldo propio y de acceso sin rol
- [x] 8.4 Hacer mockups de checkout, resultado, página del gateway simulado, saldo del owner y simulador en `docs/mockups/payments/`; verificar que los archivos existen y coinciden con las páginas implementadas

## 9. payments: simulador

- [x] 9.1 Agregar los endpoints `/api/v1/simulador/*` (fallas, breakers, forzar liberación, línea de tiempo), registrados solo con `PAYMENTS_SIMULADOR=true` y para `admin`; verificar con tests de integración con el simulador habilitado y deshabilitado (404)
- [x] 9.2 Implementar la página `/simulador`: orden simulada por la API con `ServiceAuth` del cliente `payments-simulador` e `Idempotency-Key` estable por formulario, fallas en caliente y breakers, línea de tiempo, panel de eventos con el grupo de consumidores `simulador`, ledger, retenciones, forzar liberación y liquidar; verificar con tests de página de cada escenario del spec `simulator`, incluido identity no disponible y doble clic

## 10. Despliegue y documentación

- [x] 10.1 Agregar las variables nuevas de payments a `docker-compose.yml` y `.env.example` con sus defaults; verificar con `docker compose config`
- [x] 10.2 Actualizar el README (sección "Cómo levantar y verificar": paso a paso del simulador con el admin demo, secretos solo de desarrollo) y el README de payments (contrato con sales, eventos, gateways simulados y fallas); verificar siguiendo los pasos documentados
- [x] 10.3 Desde un clon limpio y solo con Docker, levantar el sistema con `docker compose up --build` y verificar con el simulador:
  - una compra aprobada con su evento y sus asientos;
  - un rechazo con reintento por el otro gateway;
  - Mercado Pago caído con el circuito abierto;
  - webhooks perdidos resueltos por la conciliación;
  - forzar liberación y liquidar;
  - el saldo visto por el owner demo.

## Workflow follow-up

- Archivar el change y agregar su entrada en `docs/bitacora.md`.
- PR de `feature/payments/etapa1-payments-core` a `service/payments`, después de integrar los changes de identity y platform.
