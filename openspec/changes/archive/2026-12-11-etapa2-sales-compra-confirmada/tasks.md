# Tasks

Todo en `services/sales`, salvo `docker-compose.yml`, `.env.example` y `docs/bitacora.md`. Sin
commits hasta que el usuario lo pruebe en local.

## 1. Configuración

- [x] 1.1 Sumar a `settings.py` (design D10):
  - `SALES_COMPRA_SECRET`, con su valor de desarrollo;
  - `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` (5);
  - `SALES_MI_COMPRA_INTENTOS` (5) y `SALES_MI_COMPRA_VENTANA_MINUTOS` (15);
  - `IDENTITY_API_URL` (`http://identity:8001`).

  Con `produccion`, `SettingsError` si el secreto es el de desarrollo o tiene menos de 32
  caracteres. Tests en `test_settings.py`: valores por omisión, valores inválidos y las dos reglas
  de producción.
- [x] 1.2 `docker-compose.yml`: sales recibe `SALES_COMPRA_SECRET` e `IDENTITY_API_URL`. Documentar
  las variables nuevas en `.env.example`. Verificar con `docker compose config` que sales las
  recibe.

## 2. Dominio

- [x] 2.1 Código de compra (design D1):
  - derivación HMAC desde `orden_id` al alfabeto de 31 símbolos;
  - formato `XXXX-XXXX-XX`;
  - normalización de la entrada (mayúsculas, sin guiones ni espacios);
  - hash con clave.

  Tests en `test_dominio_codigo_compra.py`:
  - 10 símbolos del alfabeto;
  - mismo código para la misma orden y distinto para otra;
  - normalización;
  - el hash no contiene el código;
  - otra clave da otro código.
- [x] 2.2 `EnvioDeConfirmacion` (design D2 y D3): canal, estado, intentos, próximo intento, y las
  transiciones `enviado`, `fallo` (backoff de 5 s · 2^n con tope de 10 minutos, y `FALLIDO` al
  vigésimo) y `sin_email`. Sumar `codigo_compra_hash` a `Orden`, solo para órdenes de invitado.
  Tests en `test_dominio_compras.py`: backoff, tope, agotamiento y que una orden de usuario no
  acepta código.
- [x] 2.3 Parámetros de `compra-confirmada` (design D4): una función pura que, dada la orden, sus
  tickets, el código y `SALES_UI_URL`, arma destinatario y parámetros por canal. Tests:
  - invitado con asientos numerados;
  - sector general sin asiento;
  - cliente con cuenta, sin `codigo_compra` y con link a `/compra/{id}`;
  - fecha en hora de Buenos Aires;
  - SMS con teléfono.
- [x] 2.4 Puertos nuevos:
  - `Confirmaciones` del repositorio: reclamar, marcar y consultar por código;
  - `NotificadorDeConfirmaciones`;
  - `CuentasDeIdentity` (`datos_de(token) -> DatosDeCuenta | None`).

## 3. Infraestructura

- [x] 3.1 Migración Alembic sobre `e7b3c1d9a5f2` (design D9):
  - `orden.codigo_compra_hash` con índice único y check de invitado;
  - tabla `envio_confirmacion` con PK `(orden_id, canal)`, check de canal y estado, e índice
    parcial de pendientes.

  Modelos en `models.py`. Tests en `test_migrations.py` (upgrade y downgrade) y en
  `test_restricciones.py`: hash repetido, código en orden de usuario, envío repetido y canal
  desconocido.
- [x] 3.2 Repositorio SQL:
  - guardar el hash y los envíos con `ON CONFLICT DO NOTHING` en la transacción del pago;
  - reclamar pendientes con `FOR UPDATE SKIP LOCKED` y lease de 60 s;
  - marcar enviado o fallido;
  - buscar orden de invitado `PAGADA` por hash o por id.

  Tests en `test_repositorio_compras.py`, incluyendo dos reclamos concurrentes que no toman el mismo
  envío.
- [x] 3.3 `NotificacionesHttp.enviar_confirmacion` (design D4): plantilla `compra-confirmada`,
  `Idempotency-Key` `<orden_id>-<canal>`, renovación del token ante 401 y sin reintentos internos.
  Tests en `test_notifications_client.py` con `httpx.MockTransport`:
  - 202;
  - 5xx y timeout como fallo;
  - 422 como fallo;
  - clave enviada;
  - el log no contiene destinatario, link ni código.
- [x] 3.4 Cliente de identity `GET /api/v1/users/me` con el token del usuario, timeout de 2 s y
  `None` ante cualquier error (design D5). Tests: 200, 401, 5xx, timeout y JSON inválido.
- [x] 3.5 Límites de "Ver mi compra" en `LimitadorRedis` (design D6): `INCR` antes de consultar,
  `DECR` al acertar, claves por IP y por email (sha256) u orden, y Redis caído deja pasar con un
  aviso. Tests de integración con Redis: 5 fallos dan 429, los aciertos no cuentan, 10 fallos
  simultáneos dejan a lo sumo 5 en 404, y el `Retry-After`.

## 4. Aplicación

- [x] 4.1 `ActualizarCompra`: con el pago aprobado guarda el código de una orden de invitado y
  registra los envíos (email siempre que haya email, SMS si hay teléfono) en la misma transacción.
  Sin email, registra `confirmacion_sin_email`. Tests en `test_casos_compras.py` y en
  `test_compras_concurrencia.py`: aplicación simultánea desde la tarea y la página con un solo
  código y un envío por canal, y monto distinto sin código ni envíos.
- [x] 4.2 `IniciarCheckout` con sesión: pide los datos de la cuenta a identity antes de crear la
  orden y los guarda como datos del comprador. Sin datos, sigue. Un reintento idempotente no llama a
  identity. Tests en `test_casos_compras.py`.
- [x] 4.3 `EnviarConfirmaciones` (design D3): reclama hasta 20 envíos, arma los parámetros, envía y
  registra el resultado. Registra la `TareaPeriodica` `confirmaciones` en `app.py`. Tests:
  - envío aceptado;
  - notifications caído con backoff;
  - agotamiento con `confirmacion_fallida` en el log;
  - el mail y el SMS de la misma orden llevan el mismo código.
- [x] 4.4 `ConsultarCompraPorCodigo` (design D6): por email o por orden, solo órdenes de invitado
  `PAGADA`, `CompraNoEncontrada` única para todos los fallos, y límites antes de consultar. Tests en
  `test_casos_compras.py`.

## 5. Presentación

- [x] 5.1 `POST /api/v1/orders/consulta` (design D6): esquemas `ConsultaCompraIn` y
  `CompraConsultadaOut`, 404 `PURCHASE_NOT_FOUND`, 422 y 429 `TOO_MANY_ATTEMPTS` con `Retry-After`,
  y OpenAPI con ejemplos. Checkout con sesión con el token para identity. Tests en
  `tests/integration/test_api_mi_compra.py`:
  - email y código;
  - orden y código;
  - código sin guiones y en minúsculas;
  - email ajeno con el mismo mensaje;
  - orden de usuario;
  - orden sin pagar;
  - 422;
  - límites;
  - el código y el link no aparecen en los logs.
- [x] 5.2 Página `/mi-compra` (design D6): formulario de email y código, consulta desde
  `?orden&codigo` en `on_load` con redirección a `/mi-compra`, la compra con sus entradas y los
  mensajes de error y de límite. Tests en `tests/unit/test_pagina_mi_compra.py`.
- [x] 5.3 `/compra/{id}`: aviso del código de compra con el email y link a `/mi-compra`, solo con la
  compra `PAGADA` de un invitado (design D7). Tests en `test_pagina_compra.py`: invitado pagado,
  invitado pendiente y cliente con cuenta.

## 6. Documentación

- [x] 6.1 README de sales:
  - el mail de compra confirmada: tarea, reintentos, Mailpit y `/fake-sms`;
  - el código de compra;
  - "Ver mi compra" con el endpoint, sus errores y límites;
  - el email del cliente desde identity;
  - las variables nuevas.

  Quitar la nota de "hasta 04b" sobre la vigencia del acceso por token.
- [x] 6.2 `docs/bitacora.md`: entrada de `etapa2-sales-compra-confirmada`.

## 7. Verificación

- [x] 7.1 En `services/sales`:
  - `uv run pytest` (toda la suite);
  - `uv run ruff check .` y `uv run ruff format --check .`;
  - desde la raíz, `openspec validate etapa2-sales-compra-confirmada --strict`.
- [x] 7.2 Desde un clon limpio con solo Docker, `docker compose up --build` desde
  `.worktrees/checkout`, y comprobar:
  - un invitado compra con teléfono, recibe el mail en Mailpit (`http://localhost:8025`) y el SMS
    en `/fake-sms`, con el mismo código;
  - el link del mail abre `/mi-compra` en una ventana privada, sin cookie, y el código sale de la
    URL;
  - "Ver mi compra" con email y código, y el 429 al quinto código equivocado;
  - un `customer` con sesión compra y recibe el mail con el link a `/compra/{id}`;
  - con notifications detenido, la compra se confirma igual y el mail llega al volver a levantarlo.

## Workflow follow-up

- Mergear primero el PR de 04a (`feature/sales/etapa2-sales-checkout-invitado`) en `service/sales`;
  esta rama sale de su commit.
- Al terminar: `/opsx:archive etapa2-sales-compra-confirmada`, un commit y el PR a `service/sales`,
  solo con la confirmación del usuario.
