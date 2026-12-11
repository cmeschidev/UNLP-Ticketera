# Design

## Context

- **Creación del intento** (`CrearIntentoDePago`): idempotente por `Idempotency-Key` y por
  `orden_id`. La respuesta (`vista_intento`, con `checkout_url`) se guarda en la tabla de
  idempotencia y se devuelve tal cual en un reintento.
- **Checkout** (`pages/checkout.py`): `CheckoutBase._entrar` resuelve la sesión con
  `ticketera-auth` y redirige al login si no hay. `VerCheckout` e `IniciarCobro` comparan
  `intento.cliente_id` con el usuario (`casos.py`, `SinPermiso`).
- **Gateway simulado** (`pages/fake_gateway.py`): al aprobar redirige a `cobro.return_url`
  (`/checkout/{id}/resultado`); al cancelar, a esa URL sin el sufijo `/resultado`, con
  `removesuffix`.
- **Bitácora de solicitudes** (`ticketera-logging`): enmascara los parámetros de query cuyo nombre
  está en `SENSITIVE_KEYS`, que incluye `token`.

Motivación y alcance: ver proposal.md. Comportamiento: ver los deltas de `payments/payment-intents`
y `payments/checkout`.

## Goals / Non-Goals

**Goals:**

- Que un comprador invitado pague con el mismo checkout, sin sesión, autorizado por un token que
  solo conoce quien recibió la `checkout_url`.
- No tocar el flujo de los intentos de usuario.

**Non-Goals:**

- Decidir quién puede comprar como invitado (admin y owner con sesión no pagan reservas de
  invitado): lo controla sales antes de crear el intento. Payments no conoce las reglas de roles
  de compra.
- Mails, datos del comprador o código de compra: son de sales y notifications.

## Decisions

### D1. Token derivado con HMAC, no aleatorio guardado

`token = base64url(HMAC-SHA256(PAYMENTS_CHECKOUT_TOKEN_SECRET, "checkout:" + intento_id))`, recortado
a 32 caracteres. Se verifica recalculándolo y comparando con `hmac.compare_digest`.

- Es siempre el mismo para un intento, así la consulta del intento y el reintento idempotente
  devuelven la misma `checkout_url` sin guardar el token.
- No hay columnas nuevas ni migraciones.
- *Alternativa descartada:* token aleatorio con su hash en la base. Un reintento con la misma clave
  o la consulta del intento no podrían devolver el token original sin guardarlo en claro.
- *Consecuencia:* rotar el secreto invalida los checkouts de invitado abiertos. Duran como mucho
  `vence_en` (15 minutos por defecto), así que se acepta y se documenta.

### D2. La respuesta guardada para idempotencia no lleva el token

`CrearIntentoDePago` guarda en la tabla de idempotencia la vista del intento con la `checkout_url`
sin token y le agrega el token al devolverla, tanto la primera vez como en un reintento. Así el
token nunca llega a la base (escenario "Token fuera de la base y de los logs").

### D3. Acceso al checkout: usuario o token

Los casos `VerCheckout` e `IniciarCobro` reciben el `usuario_id` (opcional) y, por nombre, el `token`
opcional; la regla está en `autorizar_checkout`. Así los llamadores existentes no cambian:

- **Intento de usuario** (`cliente_id` sin el prefijo): exige `usuario_id == cliente_id`; si no,
  `SinPermiso`, como hoy.
- **Intento de invitado** (`cliente_id` con `invitado:`): exige el token válido; si falta o no
  coincide, `NoEncontrado`, para no revelar que el intento existe. La sesión no se mira.

El dominio expone `IntentoDePago.es_de_invitado`. La firma y la verificación del token van detrás de
un puerto `FirmaDeCheckout` (implementación HMAC en `infrastructure/`), para probar los casos con un
fake. La validación de `cliente_id` en la creación rechaza `invitado:` vacío (422).

### D4. Las páginas toman el token de la query y lo conservan

- `CheckoutBase._entrar` lee `token` de la query. Si el intento es de invitado, no pide sesión ni
  redirige al login. Si es de usuario, sigue como hoy.
- Para saber si es de invitado antes de pedir sesión, la página carga el intento primero. Un
  inexistente muestra "Pago no encontrado" sin pasar por el login, como hoy.
- `IniciarCobro` arma la `return_url` del cobro como `/checkout/{id}/resultado?token=…` para un
  invitado. El gateway simulado deja de usar `removesuffix` y arma la URL de cancelación con
  `urlsplit`, conservando la query.
- El botón "Elegir otro medio de pago" de la página de resultado conserva el token.

*Alternativa descartada:* guardar el token en el estado de Reflex o en una cookie después de la
primera visita. El regreso desde el gateway es una navegación completa y el estado podría no estar;
la query es explícita y ya está enmascarada en la bitácora.

### Secuencia del invitado

```mermaid
sequenceDiagram
    participant N as Navegador (invitado)
    participant S as sales
    participant P as payments
    participant G as gateway simulado
    S->>P: POST /api/v1/intentos-de-pago (cliente_id invitado:orden-123)
    P-->>S: 201 checkout_url /checkout/{id}?token=T
    S-->>N: redirige a checkout_url
    N->>P: GET /checkout/{id}?token=T
    P->>P: intento de invitado, verifica T (HMAC)
    P-->>N: checkout con monto y medios
    N->>P: elegir Mercado Pago
    P->>G: crear cobro (return_url /checkout/{id}/resultado?token=T)
    P-->>N: redirige a la página del gateway
    N->>G: aprueba
    G-->>N: redirige a /checkout/{id}/resultado?token=T
    N->>P: GET resultado?token=T
    P-->>N: "Pago aprobado"; a los 5 s, return_url de sales
```

### Contratos, roles y fallas

- **API:** `POST /api/v1/intentos-de-pago` y `GET /api/v1/intentos-de-pago/{intento_id}` no cambian
  de forma ni de roles (`payments:client`). Para un `cliente_id` con `invitado:`, `checkout_url`
  lleva `?token=…`. Errores: 422 por `cliente_id` `invitado:` vacío; el resto, igual que hoy.
- **Páginas:** `/checkout/{intento_id}` y `/checkout/{intento_id}/resultado` sin rol para un intento
  de invitado (autoriza el token); con sesión y dueño para un intento de usuario.
- **Interacciones:** sales → payments sigue siendo sincrónica con token de servicio y su
  comportamiento ante fallas no cambia. No hay eventos de dominio nuevos: `payments.pago.aprobado`
  y el vencimiento ya llevan `orden_id`, que es lo que sales usa.
- **Concurrencia e idempotencia:** sin cambios. El intento se bloquea con `SELECT … FOR UPDATE` al
  iniciar el cobro, y un doble clic devuelve el mismo cobro. El token no agrega estado.
- **Caché:** no aplica.

### docker-compose

Sin contenedores ni puertos nuevos. `PAYMENTS_CHECKOUT_TOKEN_SECRET` tiene un valor por defecto de
desarrollo en `settings.py` (al menos 32 caracteres; uno más corto es `SettingsError`), así que
`docker compose up --build` funciona sin `.env`. Se documenta en `.env.example`.

## Risks / Trade-offs

- [El token viaja al gateway en la `return_url`] → Solo autoriza ver y pagar ese intento, que vence a
  los 15 minutos; con un gateway real se usaría una URL de retorno sin token y un intercambio en el
  servidor. Queda anotado.
- [Quien reciba el link puede pagar] → Es lo decidido (Q8): el link es compartible mientras dura el
  intento, y pagar una orden ajena no le da las entradas a quien paga.
- [Un admin con sesión abre el link de un invitado y paga] → Payments no aplica la regla de roles;
  sales no le crea intentos de invitado a una sesión de admin u owner.
- [Rotar el secreto corta checkouts abiertos] → Duran como mucho 15 minutos; se documenta.

## Migration Plan

1. Desplegar payments: los intentos existentes son todos de usuario y no cambian.
2. Después, `etapa2-sales-checkout-invitado` empieza a crear intentos de invitado.
3. Rollback: revertir el commit, antes que sales o después de revertir sales (ver proposal.md).
