# Tasks

Todo en `services/sales`, salvo `docker-compose.yml` y `docs/bitacora.md`. Sin commits hasta que el usuario lo pruebe en local.

## 1. Configuración

- [x] 1.1 Sumar a `settings.py` (design D6):
  - `SALES_VERIFICACION_EMAIL` (true);
  - `SALES_ENTORNO` (`desarrollo` | `produccion`);
  - `SALES_VERIFICACION_SECRET`, con su valor de desarrollo;
  - `NOTIFICATIONS_API_URL` (`http://notifications:8005`).

  `SettingsError` si `produccion` va con la verificación apagada o con el secreto por omisión, y
  `log.warning("verificacion_email_desactivada")` al arrancar con la verificación apagada.
  Tests en `test_settings.py`:
  - valores por omisión;
  - entorno inválido;
  - producción con flag apagado;
  - producción con secreto por omisión;
  - el aviso en el log.
- [x] 1.2 `docker-compose.yml`: `SERVICE_CLIENT_SALES_ROLES` con `notifications:send` y las cuatro
  variables nuevas de sales (design D12); documentarlas en `.env.example`.

## 2. Dominio

- [x] 2.1 `Orden` y `Ticket` con `Dueño` en lugar de `usuario_id` obligatorio (design D1):
  - `Orden.para` copia el dueño de la reserva;
  - la orden de invitado lleva los datos del comprador;
  - `PedidoDeIntento.para` usa `invitado:<orden_id>` (design D8);
  - `orden_creada` y `compra_confirmada` con `usuario_id` nulo e `invitado` (design D10).

  Tests en `test_dominio_compras.py`:
  - orden y tickets de una reserva de invitado;
  - `cliente_id` del intento;
  - los eventos no traen datos del comprador.
- [x] 2.2 `VerificacionComprador` (design D2 y D3):
  - datos, hash, vencimiento, intentos, `enviado_en`, `verificado_en`;
  - operaciones `guardar_datos`, `nuevo_codigo`, `verificar` y `puede_reenviar`;
  - generación del código con `secrets` y hash HMAC con clave.

  Tests unitarios:
  - vigencia acotada por la reserva;
  - mismos datos no regeneran;
  - datos nuevos invalidan la verificación;
  - 5 errores agotan;
  - código vencido;
  - reenvío antes y después de 60 s;
  - el hash no contiene el código.
- [x] 2.3 Errores nuevos y puerto `Notificador` (verificado con los fakes de los tests unitarios):

  | Error | Respuesta |
  | --- | --- |
  | `CompradorNoVerificado` | 409 `BUYER_NOT_VERIFIED` |
  | `DatosDeCompradorRequeridos` | 409 `BUYER_DATA_REQUIRED` |
  | `CodigoInvalido` | 422 `VERIFICATION_CODE_INVALID`, con intentos restantes |
  | `CodigoVencido` | 409 `VERIFICATION_CODE_EXPIRED` |
  | `IntentosAgotados` | 409 `VERIFICATION_ATTEMPTS_EXCEEDED` |
  | `ReenvioDemasiadoPronto` | 429 `VERIFICATION_RESEND_TOO_SOON`, con segundos |
  | `NotificacionesNoDisponibles` | 503 `NOTIFICATIONS_UNAVAILABLE` |

## 3. Base de datos

- [x] 3.1 Modelos y migración de Alembic sobre `d4f2a7c9e1b3` (design D11):
  - `orden`:
    - `usuario_id` nulo;
    - `invitado_id` con FK, check de un dueño y `uq_orden_invitado_clave`;
    - columnas `comprador_*` con `ck_orden_comprador_invitado`;
  - `ticket`: `usuario_id` nulo, `invitado_id` con FK, check de un dueño e índice;
  - tabla `verificacion_comprador`;
  - `downgrade` que falla si hay órdenes o tickets de invitado.

  Tests:
  - `test_migrations.py`: upgrade, downgrade sin invitados, downgrade rechazado con invitados, y
    modelos iguales a las migraciones;
  - `test_restricciones.py`: orden y ticket sin dueño o con dos, orden de invitado sin email, misma
    clave del mismo invitado, intentos fuera de 0..5.
- [x] 3.2 Repositorio SQL:
  - `orden_por_clave` por dueño;
  - guardar y leer orden y tickets con `invitado_id` y datos del comprador;
  - leer, crear y actualizar `verificacion_comprador` bajo el lock de la reserva.

  Tests en `test_repositorio_compras.py`.
- [x] 3.3 Lecturas (`SqlLecturaCompras`) que devuelven el dueño de la orden y del ticket; tests de
  integración.

## 4. Infraestructura: notifications

- [x] 4.1 `notifications_client.py` (design D5):
  - `POST /api/v1/envios` con token de servicio, `Idempotency-Key` y el cuerpo de
    `verificacion-email`;
  - timeout de 3 s y un reintento con la misma clave ante timeout o 5xx;
  - renovación del token ante 401;
  - todo fallo pasa a `NotificacionesNoDisponibles`.

  Wiring en `container.py`. Tests con `httpx.MockTransport`:
  - 202;
  - timeout + reintento con la misma clave;
  - 5xx persistente;
  - 401 renovado;
  - 422;
  - token no disponible;
  - el código no aparece en los logs.

## 5. Casos de uso

- [x] 5.1 `GuardarComprador`, `ReenviarCodigo` y `VerificarCodigo` (design D4):
  - autorización por token dueño de una reserva `PENDIENTE` vigente sin orden;
  - lock de la reserva;
  - turno de envío fijado antes de enviar y liberado si notifications falla;
  - `Idempotency-Key` determinística;
  - con el flag apagado, verificado sin enviar.

  Tests en `test_casos_verificacion.py`, uno por escenario de `sales/guest-buyer`:
  - guardado;
  - mismos datos;
  - cambio de datos;
  - notifications caído y reintento inmediato;
  - reenvío pronto y tardío;
  - código correcto, erróneo, vencido y agotado;
  - flag apagado.
- [x] 5.2 `IniciarCheckout` recibe el dueño del pedido (design D7):
  - reserva de usuario como hoy;
  - reserva de invitado:
    - token dueño;
    - 403 para `admin` o `event_owner`;
    - `BUYER_NOT_VERIFIED` sin `verificado_en`;
    - copia de los datos del comprador a la orden.

  Tests en `test_casos_compras.py`:
  - invitado verificado → 201 con `cliente_id` de invitado;
  - sin verificar o sin datos → 409;
  - otro token → 404;
  - sesión de admin u owner con la cookie dueña → 403;
  - sesión de customer con la cookie dueña → orden de invitado;
  - misma clave en dos reservas del invitado → 409.
- [x] 5.3 `ConsultarOrden`, `ConsultarTickets` (`de_orden`, `por_codigo`) y `ActualizarCompra`
  autorizan por sesión, token de invitado o `admin`, con la función común de dueño (design D9).
  Tests: invitado dueño, otro token, admin, y token vencido → no encontrada.
- [x] 5.4 `AplicarResultadoDePago` y `EmisorDeTickets` emiten los tickets de una orden de invitado con
  su `invitado_id`, y `CompraConfirmada` sale con `invitado: true`. Test de un pago aprobado de
  invitado.
- [x] 5.5 Tests de integración de concurrencia en `test_compras_concurrencia.py`:
  - 10 verificaciones erróneas simultáneas → 5 errores contados;
  - 3 reenvíos simultáneos → un envío;
  - 5 checkouts simultáneos de un invitado → una orden y un intento.

## 6. API

- [x] 6.1 Endpoints `PUT /api/v1/reservations/{id}/comprador`, `POST …/comprador/codigo` y
  `POST …/comprador/verificacion`:
  - esquemas `CompradorIn`, `CompradorOut` y `VerificacionIn`;
  - el `Solicitante` existente;
  - `Retry-After` en el 429 y en el 503;
  - summary, tags y respuestas declaradas en OpenAPI (design D7).

  Tests en `test_api_verificacion.py` para cada código de estado.
- [x] 6.2 Checkout con `Solicitante` en lugar de `require_comprador`:
  - 401 sin credenciales;
  - 404 con solo un token sobre una reserva de usuario;
  - los 403 de siempre;
  - 409 `BUYER_NOT_VERIFIED`.

  `GET /api/v1/orders/{id}`, `GET …/tickets` y `POST /api/v1/tickets/consulta` aceptan el token de
  invitado, y las descripciones de OpenAPI se actualizan. Tests en `test_api_compras.py` y
  `test_api_tickets.py`:
  - invitado dueño;
  - otro token;
  - sin credenciales → 401;
  - servicio → 403;
  - la bitácora de solicitudes no contiene el token ni el código.

## 7. Páginas

- [x] 7.1 `/reservas/{id}` para una reserva de invitado `PENDIENTE`, en tres pasos (design D9):
  1. formulario, con validación de emails iguales ("Los emails no coinciden");
  2. código, con "Reenviar el código" habilitado según `reenvio_desde`, "El código no es correcto"
     con los intentos restantes y "No pudimos enviar el código, probá de nuevo";
  3. "Pagar".

  Con el flag apagado se saltea el código. Se elimina `AVISO_PAGO_INVITADO`. Tests en
  `test_pagina_reserva.py` para cada paso y mensaje.
- [x] 7.2 `/compra/{id}` y `/entradas` aceptan la cookie del invitado antes de resolver la sesión;
  `/entradas` oculta "Mis entradas" a un invitado. Tests en `test_pagina_compra.py` y
  `test_pagina_entrada.py`:
  - regreso de payments con la cookie;
  - otra cookie con sesión → "Compra no encontrada";
  - sin sesión ni cookie → login.

## 8. Documentación

- [x] 8.1 README de sales:
  - el recorrido del invitado (reservar, datos, código en Mailpit `http://localhost:8025`, pagar en
    el simulador, ver la compra);
  - los endpoints nuevos y los códigos de error;
  - las variables nuevas y el uso de `SALES_VERIFICACION_EMAIL=false` en el stress test;
  - la vigencia del acceso por token (24 h) hasta 04b.
- [x] 8.2 Restaurar en `docs/bitacora.md`, en su lugar cronológico (después de
  `etapa2-payments-checkout-invitado`, 2026-12-11), las entradas de `etapa2-catalog-contrato-eventos`
  (commit `ee510dc`) y `etapa2-identity-customer-minimo` (commit `0f8bbdb`), copiadas textuales
  (design D13).

## 9. Verificación

- [x] 9.1 `uv run pytest` completo de sales, `uv run ruff check` y `ruff format --check`, y
  `openspec validate --specs --strict` después de sincronizar.
- [x] 9.2 Desde un clon limpio con solo Docker, `docker compose up --build` desde
  `.worktrees/checkout`:
  1. identity con el rol nuevo del cliente `sales`;
  2. reservar sin sesión en `http://localhost:3003`;
  3. cargar los datos y leer el código en Mailpit;
  4. verificar y pagar en el simulador de payments;
  5. volver a `/compra/{id}` y ver las entradas y su detalle sin sesión;
  6. repetir con `SALES_VERIFICACION_EMAIL=false` sin código.

  Comprobar que un `customer` con sesión sigue comprando como antes, sin formulario.

## Workflow follow-up

- Prueba local del usuario antes de cualquier commit.
- Archivar el change con su entrada en `docs/bitacora.md`. Va en un solo commit con el código, los
  tests, las specs sincronizadas, la entrada de bitácora y las dos entradas restauradas.
- PR `feat(sales): ...` de `feature/sales/etapa2-sales-checkout-invitado` a `service/sales`, solo con
  confirmación del usuario.
- Después: change 04b `etapa2-sales-compra-confirmada`.
