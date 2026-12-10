# Design

## Context

`notifications`, en `dev` desde `etapa1-notifications-service`, ya tiene:

- **Agregado `Notificacion`** en la tabla `notificacion`, con estados `pendiente`, `enviada` y `fallida`,
  backoff exponencial y un máximo de intentos.
- **Entrega periódica.** `EntregarPendientes` toma cada pendiente con
  `SELECT … FOR UPDATE SKIP LOCKED`, la entrega dentro de la misma transacción y la guarda. Corre cada
  `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS` (10 s).
- **Consumo de eventos** de Redis Streams con grupo de consumidores (`sales.cortesia`), idempotente por
  `UNIQUE (event_id, plantilla)`.
- **Envío directo** (`POST /api/v1/envios`) sincrónico. Renderiza, envía por SMTP y responde 201, o 503
  si falla. Los parámetros secretos nunca se persisten. La idempotencia está en la tabla
  `idempotencia_envio`.
- **Plantillas como constantes Python** (`domain/plantillas.py`), con `string.Template`, un layout HTML
  fijo y los conjuntos `requeridos`, `opcionales` y `secretos`.
- **Resiliencia.** Circuit breaker (`pybreaker`) y timeouts hacia identity y SMTP.

Ningún servicio llama todavía a `POST /api/v1/envios`. Por eso cambiar su contrato no requiere
coordinación.

## Goals / Non-Goals

**Goals:**

- Que todo envío pase por la cola durable y se entregue con reintentos, también los directos.
- Que la entrega arranque apenas se encola el envío, sin esperar el intervalo de sondeo, y que no
  dependa de Redis para ser correcta.
- Guardar los secretos de un envío pendiente sin dejarlos legibles, y borrarlos al terminar.
- Plantillas administrables por API, con variables declaradas, variantes `email` y `sms` y renderizado
  seguro.
- Canal SMS detrás de un puerto, con un gateway simulado que se pueda romper a voluntad.

**Non-Goals:**

- Historial de versiones de plantillas: se guarda solo la vigente y su número de versión.
- Reenvío manual de fallidos, preferencias de usuario, mensajes promocionales y push o avisos dentro
  de la app.
- Teléfono en identity: el teléfono llega en el pedido.
- Integrar a identity como cliente del envío directo. Va en un change de identity aparte.
- Proveedores reales de SMS o de mail.

## Decisions

### Contexto acotado y agregados

Todo ocurre en el bounded context **notifications**. No cambia ningún otro servicio ni ningún evento.

- **`Notificacion`** (existente) suma estos campos:
  - `canal` (`email` o `sms`);
  - `destino`: email o teléfono del pedido directo; nulo en los envíos por evento, que resuelven el
    email en identity al entregar;
  - `plantilla_version`, la versión usada al entregar;
  - `secretos_cifrados` (bytes, nulo cuando no hay o ya se borraron).

  `user_id` pasa a ser opcional: un envío directo puede no tener usuario.
- **`Plantilla`** (nuevo agregado) tiene:
  - `nombre`, que es su identidad;
  - `descripcion`;
  - `variables`: lista de `{nombre, requerida, secreta, descripcion}`;
  - `variantes`: `{email: {asunto, html, texto}, sms: {texto}}`;
  - `activa`, `sistema` y `version`;
  - `actualizada_en` y `actualizada_por`.

  Sus invariantes son: al menos una variante, variantes que usan solo variables declaradas, sintaxis
  válida y nombre en kebab-case de hasta 64 caracteres.
- **Domain events:** no se publican eventos nuevos. El aviso de encolado (ver abajo) es una señal
  técnica interna, no un evento de dominio. No tiene contrato ni sobres versionados.

### Cola: PostgreSQL como fuente de verdad, Redis Streams como aviso

La tabla `notificacion` es la cola. Encolar es insertar una fila `pendiente` con
`proximo_intento_en = ahora`. Después del commit, `AvisoDeCola.avisar(id)` hace
`XADD notifications.cola MAXLEN ~ 1000 * envio_id <id>`.

El worker reemplaza la espera fija por `XREAD BLOCK <intervalo_ms> STREAMS notifications.cola <ultimo_id>`
(cada proceso lee todos los avisos, sin grupo). Con cualquier aviso, o al vencer el bloqueo, corre un
lote de `EntregarPendientes`.

- No hace falta grupo de consumidores ni ACK: el aviso solo despierta al worker, y la exclusión la da
  `FOR UPDATE SKIP LOCKED`. Si dos procesos se despiertan con el mismo aviso, uno toma la fila y el
  otro no encuentra nada.
- Si `XADD` falla, se loguea `aviso_cola_fallido` y se sigue. El envío ya está en la base y lo toma el
  próximo sondeo. Si `XREAD` falla, el worker duerme el intervalo y reintenta: queda en sondeo puro.
- Los reintentos con backoff no usan el aviso. Los toma el sondeo cuando vence `proximo_intento_en`.

**Alternativas descartadas:**
- **Solo Redis Streams como cola:** suma dead-letter, reclamo de mensajes colgados y doble escritura
  con el registro.
- **Solo sondeo:** la entrega tarda hasta 10 s.
- **`LISTEN/NOTIFY` de PostgreSQL:** sería otra forma de aviso, pero el proyecto ya estandariza en
  Redis Streams. El usuario eligió combinar ambos.

```mermaid
sequenceDiagram
    participant S as Servicio cliente
    participant API as notifications API
    participant DB as PostgreSQL (notificacion)
    participant R as Redis (notifications.cola)
    participant W as Worker de entrega
    participant C as Canal (SMTP / gateway SMS)
    S->>API: POST /api/v1/envios (Idempotency-Key)
    API->>DB: plantilla vigente + validar render
    API->>DB: INSERT notificacion pendiente (secretos cifrados) + idempotencia (misma tx)
    API-->>S: 202 {envio_id, estado: pendiente}
    API->>R: XADD envio_id (si falla, solo log)
    R-->>W: XREAD despierta
    W->>DB: SELECT … FOR UPDATE SKIP LOCKED
    W->>W: descifrar secretos + render (versión vigente)
    W->>C: enviar (timeout + circuit breaker)
    alt aceptado
        W->>DB: enviada, borrar secretos, plantilla_version
    else falla transitoria
        W->>DB: intentos+1, proximo_intento_en = backoff
    else falla definitiva / intentos agotados
        W->>DB: fallida, borrar secretos, ultimo_error
    end
```

### Envío directo encolado

El caso de uso `EncolarEnvioDirecto` reemplaza a `EnviarDirecto`:

1. Valida el destinatario según el canal.
2. Carga la plantilla activa y la variante del canal.
3. Renderiza una vez para validar, con parámetros requeridos, desconocidos y el largo del SMS, y
   descarta el resultado.
4. Separa los parámetros secretos y los cifra.
5. Inserta la notificación y la fila de idempotencia en una transacción, y responde 202.

La idempotencia no cambia: `hash_pedido` (SHA-256) suma `canal` y `destino`, y la respuesta guardada
pasa a ser la del 202. Dos pedidos simultáneos con la misma clave chocan en la PK
`(cliente, clave)` de `idempotencia_envio`. El perdedor relee y devuelve la respuesta guardada, como
hoy.

Se quita la restricción de `envio_directo` por plantilla: cualquier plantilla activa con variante
para el canal admite envío directo. Los clientes con `notifications:send` son servicios de confianza.

### Secretos cifrados

`CifradorDeSecretos` es un puerto de dominio. Lo implementa `MultiFernet` de `cryptography`, con las
claves de `NOTIFICATIONS_CLAVE_CIFRADO`: una o varias claves Fernet separadas por coma. La primera
cifra y todas descifran, lo que permite rotar la clave.

- Se cifra un JSON con solo los parámetros secretos. En `parametros` (JSONB) quedan los demás, y los
  secretos como `"[redactado]"`.
- Al quedar `enviada` o `fallida`, `secretos_cifrados` se pone en `NULL` en la misma transacción.
- Si no se puede descifrar (`InvalidToken`), la falla es definitiva con el motivo `secreto_ilegible`.
- El compose trae una clave por defecto marcada como de desarrollo. Una clave con formato inválido
  hace fallar el arranque con `SettingsError`.

Los envíos por evento siguen sin secretos, pero pasan por el mismo camino.

### Plantillas en la base, Jinja2 en sandbox

- **Tabla `plantilla`:** PK `nombre`, `variables` y `variantes` en JSONB, `version` (int), `activa`,
  `sistema`, `descripcion`, `actualizada_en` y `actualizada_por`.
- **Renderizado:** `jinja2.sandbox.ImmutableSandboxedEnvironment` con `StrictUndefined` y
  `autoescape` solo para el HTML.
  - El texto y el SMS se renderizan en un entorno sin autoescape.
  - El HTML renderizado se inserta en el layout tiketeAR existente, que pasa a ser una plantilla
    Jinja2 interna del código, no editable.
- **Validación al guardar:**
  - `env.parse()` de cada campo, con 422 por `TemplateSyntaxError`;
  - `jinja2.meta.find_undeclared_variables()`, con 422 si usa variables no declaradas;
  - nombres de variables válidos como identificadores;
  - no se puede declarar secreta una variable que la variante SMS o el asunto muestran en claro sin
    estar marcada. Esta última es una advertencia, no un error.
- **Validación al encolar:** render completo con los parámetros. Los valores se limitan a JSON
  (`str`, `int`, `float`, `bool`, `list`, `dict`, `null`), con un tamaño total de hasta 16 KB. Los
  secretos deben ser `str`. Un SMS renderizado puede tener hasta 480 caracteres.
- **Al entregar** se renderiza de nuevo con la versión vigente y se guarda `plantilla_version`. Si la
  plantilla quedó inactiva o ya no valida con los parámetros, la falla es definitiva con el motivo
  `plantilla_invalida`.
  - Se eligió renderizar al entregar, y no guardar el mensaje ya renderizado, para no persistir el
    secreto dentro del cuerpo.
- **Control de concurrencia:** locking optimista.

  ```sql
  UPDATE plantilla SET …, version = version + 1 WHERE nombre = :n AND version = :v
  ```

  Si no afecta filas, responde 409. Las altas simultáneas chocan en la PK y una responde 409.
- **Reglas de eventos:** la regla de `sales.cortesia.emitida` sigue en código y referencia la plantilla
  `cortesia-emitida` por canal `email`.
  - Cada regla declara `(plantilla, canal, variables que usa)`.
  - El `PUT` de una plantilla del sistema verifica que siga teniendo esas variantes y variables.
    Si no, responde 409.
- **Carga inicial:** migración de datos con `INSERT … ON CONFLICT (nombre) DO NOTHING` de las dos
  plantillas. Su contenido es el mismo que hoy, convertido de `$var` a `{{ var }}`.
  `completar-registro` suma una variante `sms`.

**Alternativas descartadas:**
- **Archivos versionados:** los descartó el usuario, porque obligan a desplegar para cambiar un texto.
- **`string.Template`:** no tiene escapado contextual, ni bucles, ni validación de variables.

### Logo de tiketeAR en los mails

Los clientes de correo más usados (Gmail, Outlook) no muestran SVG, y una URL a
`http://localhost:3005` no sirve fuera de la máquina local. Por eso:

- `notifications/assets/logo-mail.png` es un PNG de unos 480 px de ancho con fondo transparente. Se
  genera una vez desde `assets/brand/logo.svg` y se versiona en el servicio.
- `CanalSmtp` arma un mensaje `multipart/related`: el HTML referencia `cid:logo-tiketear` y el PNG va
  adjunto en línea con ese `Content-ID`. El layout lleva el logo en el encabezado, con `alt="tiketeAR"`
  y el texto de la marca como respaldo si el cliente bloquea imágenes.
- La vista previa del editor y de la API reemplaza `cid:logo-tiketear` por un `data:` URI del mismo
  PNG, para que el navegador lo muestre.
- Los SMS no tienen imágenes: el layout de SMS antepone `tiketeAR: ` al texto. Ese prefijo cuenta en
  el límite de 480 caracteres.

### Editor de plantillas

La interfaz Reflex de notifications suma páginas solo para el rol `admin`. Sin ese rol muestran
"sin permiso", igual que `/envios`.

- **`/envios`:** suma un botón "Plantillas" que lleva a `/plantillas`; como la página es solo de admin, solo lo ve el admin.
- **`/plantillas`:** tabla con nombre, descripción, canales, estado, si es del sistema y versión.
  Tiene filtro por estado y un botón "Nueva plantilla".
- **`/plantillas/nueva` y `/plantillas/[nombre]`:** formulario con nombre (solo en el alta),
  descripción y una tabla editable de variables (nombre, requerida, secreta).
  - Hay pestañas por canal. **Email** tiene asunto, HTML y texto; **SMS** tiene el texto con contador
    de caracteres. Se puede agregar o quitar cada variante.
  - Un panel de vista previa usa un JSON de parámetros de ejemplo, que se completa con las variables
    declaradas. Muestra el HTML en un `iframe` con `sandbox` (sin scripts), el texto y el SMS.
  - "Guardar" envía la `version` leída. Ante un 409 de versión muestra "La plantilla cambió mientras
    la editabas" y ofrece recargarla sin perder lo escrito. Los errores de validación se muestran
    junto al campo y la variante.
  - Hay botones para activar y desactivar. En las plantillas del sistema el de desactivar está
    deshabilitado.
- Las páginas llaman a los casos de uso de aplicación (los mismos que la API), no a la API por HTTP.
  La sesión se resuelve con `ticketera-auth`, como en `/envios`.
- El borrador del formulario vive en el estado de la página. Si la sesión vence en medio de la
  edición se aplica el criterio de ADR-0001: se guarda el borrador antes de redirigir a renovar y se
  restaura al volver.
- La edición la hace un admin a la vez. Si dos admins editan la misma plantilla, el control de
  versión evita pisar cambios.

### Canal SMS y gateway simulado

- **Puertos.** `CanalEmail` pasa a ser `Canal` con `enviar(destino, mensaje)`. Hay dos adaptadores:
  `CanalSmtp` (existente) y `CanalSmsHttp` (nuevo). El caso de entrega elige el adaptador por
  `notificacion.canal`.
- **`CanalSmsHttp`:** `POST {NOTIFICATIONS_SMS_URL}/mensajes` con httpx.
  - Timeout `NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS` (3 s) y circuit breaker propio (`pybreaker`).
  - 5xx, timeout y circuito abierto son `FallaTransitoria`.
  - 4xx es `FallaDefinitiva("destinatario_rechazado")`.
- **Gateway simulado** en `notifications/fake_sms/`, como `payments/fake_gateways`:
  - router FastAPI bajo `/fake-sms/api`;
  - página Reflex `/fake-sms` con la bandeja, el botón de vaciar y los controles de falla;
  - se monta solo si `NOTIFICATIONS_SMS_SIMULADOR=true`.
- **Datos del simulador, en Redis:**
  - los mensajes en la lista `notifications:fake-sms:bandeja`, hasta 500 (`LPUSH` y `LTRIM`);
  - las fallas en el hash `notifications:fake-sms:fallas`.

  La lista se borra al arrancar el servicio, así no queda nada entre reinicios, como en Mailpit. Si
  Redis no está, el simulador responde 503, y para el canal es una falla transitoria.
- `NOTIFICATIONS_SMS_URL` vale por defecto `http://localhost:8005/fake-sms/api`: dentro del contenedor,
  el servicio se llama a sí mismo.

### Endpoints nuevos y modificados

Todos responden errores con `ErrorOut {detail}` y 422 de validación de FastAPI. Los de admin usan
`require_roles("admin")` y los de servicio, `require_service("notifications:send")`.

| Método y ruta | Rol | Request | Respuesta | Errores |
|---|---|---|---|---|
| `POST /api/v1/envios` (modificado) | servicio `notifications:send` | Header `Idempotency-Key`. `EnvioDirectoIn {plantilla, canal: "email"\|"sms", destinatario: {user_id?, email?, telefono?}, parametros: dict}` | 202 `EnvioAceptadoOut {envio_id, estado: "pendiente", creada_en}` | 400 sin clave, 401, 403, 409 clave con otro cuerpo, 422 plantilla, canal, destinatario o parámetros |
| `GET /api/v1/envios` (modificado) | `admin` | query `estado`, `canal`, `plantilla`, `user_id`, `desde`, `limite` | 200 `EnviosOut` (cada `EnvioOut` suma `canal` y `destino`) | 401, 403, 422 |
| `GET /api/v1/envios/{envio_id}` (modificado) | `admin` | — | 200 `EnvioDetalleOut` (+ `canal`, `destino`, `plantilla_version`) | 401, 403, 404 |
| `GET /api/v1/plantillas` | `admin` | query `activa?`, `canal?` | 200 `PlantillasOut {items: [PlantillaResumenOut {nombre, descripcion, canales, activa, sistema, version}]}` | 401, 403 |
| `GET /api/v1/plantillas/{nombre}` | `admin` | — | 200 `PlantillaOut {nombre, descripcion, variables[], variantes, activa, sistema, version, actualizada_en, actualizada_por}` | 401, 403, 404 |
| `POST /api/v1/plantillas` | `admin` | `PlantillaIn {nombre, descripcion, variables[], variantes}` | 201 `PlantillaOut` | 401, 403, 409 nombre repetido, 422 validación |
| `PUT /api/v1/plantillas/{nombre}` | `admin` | `PlantillaCambioIn {version, descripcion, variables[], variantes, activa}` | 200 `PlantillaOut` | 401, 403, 404, 409 versión o regla del sistema, 422 |
| `DELETE /api/v1/plantillas/{nombre}` | `admin` | — | 204 | 401, 403, 404, 409 plantilla del sistema |
| `POST /api/v1/plantillas/{nombre}/vista-previa` | `admin` | `VistaPreviaIn {canal, parametros}` | 200 `VistaPreviaOut {canal, asunto?, html?, texto}` | 401, 403, 404, 422 |
| `POST /fake-sms/api/mensajes` | ninguno (simulador) | `{para, texto}` | 202 `{mensaje_id}` | 404 deshabilitado, 500 o 503 por falla inyectada |
| `GET /fake-sms/api/mensajes`, `DELETE /fake-sms/api/mensajes` | ninguno | — | 200 lista, 204 | 404 deshabilitado |
| `PUT /fake-sms/api/fallas` | ninguno | `{caido, latencia_ms, tasa_error}` | 200 | 404 deshabilitado |

El cambio de 201 a 202 en `POST /api/v1/envios` es incompatible. Se hace en `/api/v1` sin versión nueva
porque el endpoint no tiene clientes: ningún servicio lo llama.

### Interacción con otros servicios

| Interacción | Tipo | Si falla |
|---|---|---|
| Servicio cliente → `POST /api/v1/envios` | sync. Solo encola: no depende de identity, SMTP ni SMS | Si la base de notifications no está, 503 de readiness; el cliente reintenta con la misma clave |
| notifications → identity `GET /api/v1/usuarios/{id}/contacto` (solo envíos por evento) | sync, al entregar | Falla transitoria con backoff. Con el circuito abierto se pospone. Si responde 404, la falla es definitiva |
| sales → `sales.cortesia` (Redis Streams) | async (sin cambios) | Lo pendiente del grupo se retoma al volver |
| notifications → SMTP o gateway SMS | sync, al entregar | Falla transitoria con backoff y circuito propio por canal: un canal caído no frena al otro |

### Cache

No se agrega cache. Las plantillas se leen de la base en cada encolado y en cada entrega: son pocas y
la consulta es por PK. Si hiciera falta, se puede sumar un cache en proceso con TTL corto, invalidado
por la versión.

### docker-compose

- **Contenedores:** no hay nuevos. El gateway SMS simulado corre dentro de `notifications`.
  - La bandeja se ve en `http://localhost:3005/fake-sms`.
  - Su API está en `http://localhost:8005/fake-sms/api`.
- **Variables nuevas** en el servicio `notifications`, con valores por defecto:
  - `NOTIFICATIONS_CLAVE_CIFRADO`, con una clave Fernet de desarrollo;
  - `NOTIFICATIONS_SMS_URL=http://localhost:8005/fake-sms/api`;
  - `NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS=3`;
  - `NOTIFICATIONS_SMS_SIMULADOR=true`.
- **Healthchecks:** sin cambios. `/health/ready` sigue verificando la base y Redis.
- **Datos demo:** las dos plantillas del sistema por migración.
  - El README suma un ejemplo de envío directo con un token de servicio, desde Swagger o curl. Muestra
    el mail en Mailpit y el SMS en `/fake-sms`.
  - Para esa prueba alcanza el cliente de servicio `identity`, que en el compose ya tiene el rol
    `notifications:send` y un secreto de desarrollo. El token se pide con client credentials a
    `POST /api/v1/oauth/token` de identity. No hace falta tocar la configuración de identity.

## Risks / Trade-offs

- **[Cambio incompatible del envío directo]** → No tiene clientes hoy. Queda documentado en la
  bitácora y en el README para el change de identity que lo va a usar.
- **[Una plantilla editada rompe envíos pendientes]** → Esos envíos quedan `fallida` con el motivo
  `plantilla_invalida`, visible en `/envios`. Las plantillas del sistema protegen las variables que
  usan las reglas.
- **[Pérdida de la clave de cifrado]** → Los pendientes con secretos fallan con `secreto_ilegible`.
  Los envíos con secretos son de vida corta (segundos) y `MultiFernet` permite rotar sin perder los
  pendientes.
- **[Jinja2 editable por un admin]** → Se usa el sandbox inmutable con `StrictUndefined`. Solo el rol
  `admin` puede guardar plantillas, y los parámetros se limitan a tipos JSON.
- **[La fila queda bloqueada durante el envío]** → La transacción sigue abierta mientras se llama al
  canal, como hoy. El timeout del canal (3 a 5 s) acota el bloqueo y `SKIP LOCKED` evita que otros
  workers esperen.
- **[El aviso de Redis se pierde]** → El sondeo periódico es la red de seguridad y la entrega sigue
  siendo correcta: solo pierde inmediatez.
- **[El simulador comparte proceso con el servicio]** → Igual que en payments. Se desactiva por
  variable en un entorno real.

## Migration Plan

1. La migración Alembic hace lo siguiente:
   - agrega `canal` (default `email`), `destino`, `plantilla_version` y `secretos_cifrados` a
     `notificacion`;
   - deja `user_id` como nullable;
   - crea `plantilla`;
   - carga las dos plantillas del sistema.

   Las filas existentes quedan con canal `email`.
2. Desplegar `notifications`. Arranca, migra y empieza a leer `notifications.cola`.
3. **Rollback:** downgrade de la migración (borra `plantilla` y las columnas nuevas; antes elimina las
   notificaciones `sms` pendientes) y redespliegue de la versión anterior.

## Open Questions

- ¿Hace falta un editor de plantillas en la interfaz? Queda para después de probar la API.
- ¿Qué servicio va a ser el primer cliente real del envío por SMS? Probablemente identity, con la
  verificación de teléfono, en una etapa posterior.
