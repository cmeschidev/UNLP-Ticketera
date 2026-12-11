# Tasks

Todo el change es de `services/payments`. Unitarios en `tests/unit/` (sin base ni red) e integración
en `tests/integration/` (PostgreSQL y Redis en contenedores).

## 1. Configuración

- [x] 1.1 Sumar `PAYMENTS_CHECKOUT_TOKEN_SECRET` a `settings.py`, con valor por defecto de desarrollo y `SettingsError` si tiene menos de 32 caracteres; documentarla en `.env.example`; verificar con tests de `load_settings` (por defecto, válida e inválida)

## 2. Dominio (payments/domain)

- [x] 2.1 `IntentoDePago.es_de_invitado` (prefijo `invitado:`) y rechazo de `invitado:` vacío al crear (`DatoInvalido` en `cliente_id`); verificar con tests en `test_domain.py`
- [x] 2.2 Puerto `FirmaDeCheckout` (`firmar(intento_id) -> str`, `verificar(intento_id, token) -> bool`) en `domain/puertos.py`; verificar que los fakes de `tests/unit/fakes.py` lo implementan

## 3. Infraestructura (payments/infrastructure)

- [x] 3.1 `FirmaHmac` (design D1): HMAC-SHA256 con el secreto, base64url recortado a 32, `compare_digest`; registrarla en el contenedor; verificar con tests unitarios: mismo intento → mismo token, otro intento u otro secreto → distinto, token alterado o vacío → inválido

## 4. Aplicación (payments/application)

- [x] 4.1 `vista_intento` agrega `?token=…` a `checkout_url` solo para intentos de invitado, y `CrearIntentoDePago` guarda en la idempotencia la vista sin token y la completa al responder (design D2); verificar con tests de `test_application.py`: intento de usuario sin token, de invitado con token, reintento con la misma clave con la misma URL y respuesta guardada sin token
- [x] 4.2 Autorización por usuario o token en `VerCheckout` e `IniciarCobro` (design D3): usuario → `SinPermiso` si no es el dueño; invitado → `NoEncontrado` sin token válido o con el de otro intento, y la sesión se ignora; `IniciarCobro` arma la `return_url` del cobro con el token para un invitado; verificar con tests unitarios de cada combinación y que sin token válido no se inicia ningún cobro

## 5. Presentación (payments/presentation)

- [x] 5.1 `CheckoutBase._entrar`: lee `token` de la query, carga el intento y solo exige sesión si es de usuario (design D4); "Elegir otro medio de pago" conserva el token; verificar con tests de páginas (`test_paginas.py`): invitado sin sesión ve el checkout, sin token o con uno ajeno ve "Pago no encontrado" sin redirigir al login, intento de usuario sin sesión sigue redirigiendo, y un cliente con sesión puede pagar el link de un invitado
- [x] 5.2 Gateway simulado: la URL de cancelación se arma con `urlsplit` y conserva la query en lugar de `removesuffix("/resultado")`; verificar con un test que la cancelación de un invitado vuelve a `/checkout/{id}?token=…` y la de un usuario sigue igual
- [x] 5.3 Test de integración de la API (`test_api_pagos.py`): crear un intento de invitado (201 con token), 422 con `invitado:` vacío, consulta con la misma `checkout_url`, 5 pedidos simultáneos con la misma clave → un intento y la misma URL, y el token ausente de las tablas de intento, idempotencia y bitácora

## 6. Documentación

- [x] 6.1 README de payments (o sección de payments del README raíz): checkout de invitado, formato de `cliente_id` y la variable nueva; verificar que coincide con `settings.py`

## 7. Verificación local (antes de cualquier commit)

- [x] 7.1 Correr `uv run pytest` en `services/payments` y `openspec validate etapa2-payments-checkout-invitado --strict`; todo en verde
- [x] 7.2 Con Docker solamente, `docker compose up --build` desde este worktree: crear un intento de invitado con un token de servicio con `payments:client` (el cliente `payments-simulador` lo tiene), abrir la `checkout_url` en una ventana privada sin sesión, pagar con Mercado Pago (simulado), ver "Pago aprobado" y el regreso a la `return_url`; además, abrir el checkout sin token y ver "Pago no encontrado", y comprobar que un intento de usuario sigue pidiendo login
- [x] 7.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear

## Workflow follow-up

- Con la confirmación del usuario: commit en `feature/payments/etapa2-payments-checkout-invitado`, archivar el change con su entrada en `docs/bitacora.md` y abrir el PR a `service/payments`. La rama parte de `dev` porque `service/payments` está 287 commits atrás: el PR también pone al día `service/payments`, y hay que avisarlo en la descripción.
