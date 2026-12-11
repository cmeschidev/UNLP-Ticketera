# Design

## Context

Desde `etapa2-notifications-cola-plantillas`, las plantillas viven en la tabla `plantilla` (variables
y variantes en JSONB) y las del sistema se cargan en la migración `9c3e5b7a2d41` con
`INSERT … ON CONFLICT (nombre) DO NOTHING`, con el contenido congelado en la propia migración. El
envío directo (`POST /api/v1/envios`) valida el pedido renderizando la plantilla, cifra los
parámetros secretos mientras el envío está pendiente y los muestra como `[redactado]`. El SMS se
prefija con `tiketeAR: ` y no puede pasar de 480 caracteres.

Las plantillas del sistema también están definidas como constantes en `domain/plantillas.py`
(`PLANTILLAS_SISTEMA`), y un test exige que coincidan con lo que congela la migración. Este change
agrega datos y esas dos constantes: no cambia API, cola, renderizado ni interfaz. Ver proposal.md.

## Goals / Non-Goals

**Goals:**

- Dejar `verificacion-email` y `compra-confirmada` disponibles en cualquier base, nueva o ya migrada,
  sin pisar ediciones del admin.
- Fijar las variables de las dos plantillas como contrato con sales.

**Non-Goals:**

- Llamar a notifications desde sales, darle a sales el rol `notifications:send` o formatear fechas y
  montos: es trabajo de `etapa2-sales-checkout-invitado` y de la configuración de platform.
- Variante `sms` del código de verificación: Q3 de la entrevista fija el código por email.

## Decisions

### D1. Una migración nueva, no editar `9c3e5b7a2d41`

Se agrega una revisión de Alembic que inserta las dos plantillas con el mismo
`ON CONFLICT (nombre) DO NOTHING` y el contenido congelado en el archivo. Editar la migración
existente no correría en las bases que ya la aplicaron.

- *Alternativa descartada:* cargarlas al arrancar el servicio desde constantes Python. Mezcla datos
  con código y vuelve a pisar o no pisar según la versión del código.
- Como con las plantillas existentes, el contenido se define en el dominio (`VERIFICACION_EMAIL`,
  `COMPRA_CONFIRMADA`) y la migración guarda una copia congelada; un test unitario verifica que son
  iguales.

### D2. `downgrade` conservador

El `downgrade` borra cada plantilla solo si sigue siendo `sistema = true` y `version = 1`. Una
plantilla editada por el admin, o creada por él con ese nombre antes de la migración, se conserva.

### D3. Contrato de variables con sales

Las plantillas son el contrato del envío directo: sales manda exactamente estas variables, ya
formateadas (notifications no formatea fechas, montos ni sectores).

**`verificacion-email`** (solo `email`)

| Variable | Requerida | Secreta | Contenido |
|---|---|---|---|
| `codigo` | sí | sí | Código de 6 dígitos |
| `vigencia_minutos` | sí | no | Minutos que vale el código (hoy 10) |
| `nombre` | no | no | Nombre del comprador |

**`compra-confirmada`** (`email` y `sms`)

| Variable | Requerida | Secreta | Contenido |
|---|---|---|---|
| `evento_nombre` | sí | no | Nombre del evento |
| `inicio_evento` | sí | no | Fecha y hora de inicio, ya formateadas |
| `cantidad_entradas` | sí | no | Cantidad de tickets de la orden |
| `link` | sí | sí | Link a la compra: `/mi-compra?orden=…&codigo=…` para un invitado, la página de la compra para un cliente con cuenta |
| `nombre` | no | no | Nombre del comprador |
| `entradas` | no | no | Lista de `{"sector", "asiento"}`; `asiento` falta en un sector general |
| `codigo_compra` | no | sí | Código de compra, solo para un comprador invitado |

`link` es secreta porque para un invitado contiene el código de compra. Sales usa como
`Idempotency-Key` del envío un valor derivado de la orden y el canal (por ejemplo
`<orden_id>-email`), así un reintento desde su outbox no manda dos mails; la idempotencia ya la
resuelve el envío directo.

### D4. Textos

El HTML usa el layout común y el estilo de enlace de las plantillas existentes. El SMS de
`compra-confirmada` es corto ("Tu compra para {evento} está confirmada. Código: {código}. Tus
entradas: {link}") y omite el código cuando no viene, para quedar holgado bajo los 480 caracteres
con un link de unos 100.

### Interacción con otros servicios

- **sales → notifications:** sincrónico, `POST /api/v1/envios` con token de servicio
  (`notifications:send`). Notifications responde 202 y entrega de forma asíncrona desde la cola. Si
  notifications no responde, el comportamiento degradado lo define sales (reintento desde el outbox
  para la confirmación, error inmediato para el código).
- No hay eventos de dominio nuevos ni cambios de contrato en la API: solo datos nuevos en la tabla
  `plantilla`.

### Roles

Sin cambios: el envío directo exige `notifications:send` (token de servicio) y el editor de
plantillas, `admin`.

### docker-compose

Sin contenedores, puertos ni healthchecks nuevos. La migración corre al arrancar el contenedor de
notifications, como las demás. Los mails se ven en Mailpit y los SMS en `/fake-sms`.

## Risks / Trade-offs

- [Sales y notifications desalineados en las variables] → La tabla D3 es el contrato; un test de
  integración de notifications envía las dos plantillas con exactamente esas variables, y sales
  reusa los mismos nombres.
- [Un admin edita `compra-confirmada` y quita una variable que sales manda] → El envío directo
  rechaza el parámetro no declarado con 422. Es el comportamiento actual de cualquier plantilla; el
  admin ve la plantilla marcada como del sistema.
- [SMS largo por un nombre de evento muy extenso] → El render rechaza más de 480 caracteres con 422;
  el texto deja margen de unos 300 caracteres para el nombre.

## Migration Plan

1. La migración nueva corre al arrancar notifications y solo inserta.
2. Rollback: `downgrade` de esa revisión (D2) o revertir el commit; nadie usa las plantillas hasta
   `etapa2-sales-checkout-invitado`.
