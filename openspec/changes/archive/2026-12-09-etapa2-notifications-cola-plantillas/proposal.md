# Proposal

## Why

Hoy notifications solo encola los avisos que nacen de eventos. El envío directo que piden otros
servicios sale en el momento y, si el servidor de mail no responde, devuelve 503 y se pierde. Además,
las plantillas están escritas en el código: sumar o corregir un mensaje exige un despliegue. Por
último, el único canal es el email. Para que el servicio sea resiliente y lo puedan usar todos los
servicios, cualquier pedido de envío tiene que quedar encolado y entregarse con reintentos. Las
plantillas tienen que poder administrarse sin desplegar, aceptar variables desde un diccionario y
servir para más de un canal.

Etapa II (alcance adicional: `docs/requerimientos.pdf` no pide notificaciones). Aporta al desafío
técnico "Arquitectura de microservicios": manejo de fallos parciales, comunicación asíncrona y
consistencia eventual.

## What Changes

- **BREAKING** `POST /api/v1/envios` deja de enviar en el momento.
  - Valida el pedido, lo encola y responde **202** con `estado: "pendiente"`, en lugar de 201 con
    `enviada`.
  - Si el canal falla, ya no responde 503: el envío se reintenta con backoff como cualquier otro.
  - Hoy ningún servicio llama a este endpoint, así que el cambio no rompe a nadie.
- El pedido directo suma el **canal** (`email` o `sms`). El destinatario del canal (email o teléfono)
  llega en el pedido, y las variables de la plantilla llegan en un diccionario `parametros`.
- **Cola durable en PostgreSQL** (la tabla de notificaciones que ya existe) para los envíos directos y
  los generados por eventos. Al encolar, se publica un aviso en un stream de Redis que despierta al
  worker, así la entrega no espera al próximo ciclo. Si Redis no está, el worker sigue por sondeo.
- **Secretos cifrados en la cola.** Los parámetros que la plantilla declara secretos se guardan
  cifrados mientras el envío está pendiente y se borran cuando queda `enviada` o `fallida`. El registro
  los muestra como `[redactado]`.
- **Plantillas en la base de datos**, administrables por el admin con una API nueva bajo
  `/api/v1/plantillas`: alta, consulta, modificación con control de versión, desactivación y vista
  previa.
  - Cada plantilla declara sus variables (requeridas, opcionales y secretas) y una variante por canal:
    email con asunto, HTML y texto, y SMS con texto.
  - Se renderizan con Jinja2 en modo sandbox, con autoescape en el HTML y el layout común de tiketeAR.
  - El layout de los mails lleva el logo de tiketeAR como imagen PNG adjunta en línea (CID), así se ve
    sin depender de una URL pública. Los SMS empiezan con `tiketeAR:`.
  - Un **editor de plantillas** en la interfaz de notifications (`/plantillas`), solo para el admin:
    lista, alta, edición de variables y variantes con vista previa, y activación o desactivación.
  - Las dos plantillas actuales (`cortesia-emitida` y `completar-registro`) se cargan con una migración
    y quedan marcadas como del sistema.
- **Canal SMS** detrás de un puerto, con un **gateway SMS simulado** dentro del servicio, como los
  gateways simulados de payments. Expone una API HTTP con fallas inyectables y una bandeja web en
  `/fake-sms`.
- El registro de envíos y la página `/envios` suman el canal y el destinatario del canal.

## Capabilities

### New Capabilities

- `notifications/templates`: plantillas en la base, con variables declaradas y variantes por canal,
  administradas por API y desde un editor en la interfaz. Incluye la validación, el renderizado
  seguro, la vista previa y el layout con el logo de tiketeAR.
- `notifications/sms`: canal SMS, el gateway SMS simulado y su bandeja web.

### Modified Capabilities

- `notifications/direct-send`: el envío directo se encola (202) con canal, destinatario del canal y
  diccionario de parámetros. Se quita la respuesta 503 por falla del canal. Los secretos se guardan
  cifrados en la cola y se borran al terminar.
- `notifications/delivery`:
  - la entrega toma las plantillas de la base y entrega por email o SMS;
  - los reintentos alcanzan también a los envíos directos;
  - se suma el aviso por Redis que despierta al worker;
  - el registro y la página `/envios` muestran el canal.

## Impact

- **Código:** `services/notifications`, en sus cuatro capas.
  - Dominio: plantilla con variantes y variables, canal, destinatario.
  - Aplicación: encolar el envío directo, entregar por canal y los casos de uso de plantillas.
  - Infraestructura: repositorio de plantillas, cifrado, canal SMS por HTTP, gateway simulado, aviso
    por Redis Streams.
  - Presentación: API de plantillas, editor de plantillas (`/plantillas`), cambios en
    `/api/v1/envios`, página de la bandeja SMS y columnas nuevas en `/envios`.
  - Assets: un PNG del logo de tiketeAR para los mails, generado a partir de `assets/brand/logo.svg`.
- **Base:** una migración agrega columnas a la notificación (canal, destinatario del canal, versión de
  plantilla, secretos cifrados), crea la tabla de plantillas y carga las dos plantillas actuales.
- **Dependencias nuevas:** `jinja2` y `cryptography` en `notifications`.
- **Variables de entorno nuevas:**
  - `NOTIFICATIONS_CLAVE_CIFRADO`, con un valor por defecto solo para desarrollo;
  - `NOTIFICATIONS_SMS_URL`, `NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS` y `NOTIFICATIONS_SMS_SIMULADOR`.

  Se agregan en `docker-compose.yml` y en `.env.example`.
- **docker-compose:** no suma contenedores. El gateway SMS simulado corre dentro de `notifications`,
  con la bandeja en `http://localhost:3005/fake-sms`.
- **Otros servicios:** sin cambios. Los eventos que consume notifications no cambian y ningún servicio
  llama todavía al envío directo.
- **Documentación:** README ("Cómo levantar y verificar", con la bandeja SMS y un ejemplo de envío) y
  `docs/bitacora.md`.

**Plan de rollback:**
1. Revertir el merge del change en `service/notifications`, o en `dev` si ya llegó.
2. Correr el downgrade de la migración: borra la tabla de plantillas y las columnas nuevas. Los envíos
   pendientes de canal SMS quedan descartados.
3. Volver a desplegar `notifications`.

Ningún otro servicio depende del contrato nuevo, así que el rollback no exige coordinar con nadie.
