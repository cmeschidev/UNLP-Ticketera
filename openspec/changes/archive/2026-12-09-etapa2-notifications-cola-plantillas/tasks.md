# Tasks

Todo el change es de `services/notifications`. Los tests unitarios van en `tests/unit/` y los de
integración (PostgreSQL y Redis en contenedores) en `tests/integration/`.

## 1. Dependencias y configuración

- [x] 1.1 Agregar `jinja2` y `cryptography` a `services/notifications` con `uv add` y actualizar `uv.lock`; verificar con `uv sync --locked`
- [x] 1.2 Sumar a `settings.py` `NOTIFICATIONS_CLAVE_CIFRADO` (una o varias claves Fernet; formato inválido → `SettingsError`), `NOTIFICATIONS_SMS_URL`, `NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS` y `NOTIFICATIONS_SMS_SIMULADOR`, con tests de `load_settings` para valores por defecto e inválidos

## 2. Dominio (notifications/domain)

- [x] 2.1 Agregado `Plantilla` con variables (requerida, secreta), variantes `email`/`sms`, `activa`, `sistema` y `version`, y sus invariantes (nombre kebab-case, al menos una variante, solo variables declaradas, sintaxis válida); tests unitarios de cada invariante
- [x] 2.2 Renderizador en sandbox (`ImmutableSandboxedEnvironment`, `StrictUndefined`, autoescape solo en HTML, layout tiketeAR con el logo `cid:logo-tiketear` como plantilla interna, prefijo `tiketeAR: ` en SMS, límites de tipos JSON y 16 KB, SMS ≤ 480): tests de escapado, listas, faltantes, desconocidos, acceso a `__class__`, logo en el layout y largo de SMS
- [x] 2.3 `Notificacion` con `canal`, `destino`, `plantilla_version`, `secretos_cifrados` y `user_id` opcional; borrar secretos al pasar a `enviada` o `fallida`; tests de las transiciones
- [x] 2.4 Puertos `Canal` (por canal), `CifradorDeSecretos`, `RepositorioDePlantillas` y `AvisoDeCola`; reglas de eventos que declaran `(plantilla, canal, variables)`; tests de la regla de cortesía con el nuevo formato
- [x] 2.5 Validación de destinatario por canal (email válido, teléfono E.164): tests unitarios

## 3. Aplicación (notifications/application)

- [x] 3.1 `EncolarEnvioDirecto` (reemplaza `EnviarDirecto`): valida destinatario, plantilla activa y variante, render de prueba, cifra secretos, encola con idempotencia y avisa después del commit; tests con fakes: 202, idempotencia, otro cuerpo, plantilla inactiva, canal sin variante, aviso fallido no impide encolar
- [x] 3.2 `EntregarPendientes` por canal: descifra, renderiza con la versión vigente, elige el canal, registra `plantilla_version`, borra secretos; fallas `plantilla_invalida`, `secreto_ilegible` y `destinatario_rechazado` definitivas; tests con fakes de canales y un canal caído que no frena al otro
- [x] 3.3 Casos de uso de plantillas: listar, ver, crear, modificar con versión (409), desactivar (409 si es del sistema), reactivar y vista previa; protección de variantes y variables que usan las reglas; tests unitarios de cada caso
- [x] 3.4 `RegistrarNotificacionDeEvento` usa la plantilla de la base y el canal de la regla; tests existentes de eventos actualizados

## 4. Infraestructura (notifications/infrastructure)

- [x] 4.1 Migración Alembic: columnas nuevas de `notificacion`, `user_id` nullable, tabla `plantilla` y carga idempotente de `cortesia-emitida` y `completar-registro` (con variante `sms`); test de migraciones (upgrade, upgrade repetido sin pisar cambios, downgrade)
- [x] 4.2 Repositorio SQL de plantillas con alta (PK → 409) y modificación optimista (`WHERE version = :v`); tests de integración con altas y modificaciones simultáneas
- [x] 4.3 Repositorio de notificaciones con los campos nuevos y filtro por canal; tests de integración de `tomar_pendiente` con dos procesos (un solo envío)
- [x] 4.4 `CifradorFernet` con `MultiFernet` (rotación, `InvalidToken` → falla definitiva); tests unitarios
- [x] 4.5 `AvisoRedis` (`XADD notifications.cola MAXLEN ~ 1000`) y worker que espera con `XREAD BLOCK` y cae a sondeo si Redis falla; tests de integración: entrega en menos de 2 s con aviso, entrega por sondeo con Redis caído, pendientes retomados al arrancar
- [x] 4.6 `CanalSmsHttp` con httpx, timeout y circuit breaker propio (5xx/timeout → transitoria, 4xx → definitiva); tests con un servidor HTTP falso
- [x] 4.7 Gateway SMS simulado en `notifications/fake_sms/` (router `/fake-sms/api`, bandeja en Redis con tope de 500, fallas inyectables, limpieza al arrancar, 404 deshabilitado); tests de integración de la API del simulador
- [x] 4.8 Generar `notifications/assets/logo-mail.png` desde `assets/brand/logo.svg` y hacer que `CanalSmtp` arme `multipart/related` con el logo en línea (`Content-ID: logo-tiketear`); tests del mensaje armado (partes, CID, alt) y verificación visual en Mailpit

## 5. Presentación (notifications/presentation)

- [x] 5.1 `POST /api/v1/envios` con el nuevo cuerpo y 202, y `GET /api/v1/envios` / `{envio_id}` con `canal`, `destino` y `plantilla_version`; tests de integración de la API (auth, 400, 409, 422, 202, secreto redactado y borrado)
- [x] 5.2 Router `/api/v1/plantillas` (listar, ver, crear, modificar, desactivar, vista previa) solo para `admin`; tests de integración de cada endpoint con sus errores y del OpenAPI con los endpoints documentados
- [x] 5.3 Página `/envios` con columnas y filtro de canal; página `/fake-sms` con la bandeja, vaciar y fallas; tests de render de las páginas
- [x] 5.4 Editor de plantillas en la interfaz: `/plantillas` (lista y filtro), `/plantillas/nueva` y `/plantillas/[nombre]` con variables, pestañas por canal, contador de SMS, vista previa en `iframe` sandbox con el logo como `data:` URI, guardado con versión (aviso de conflicto sin perder lo escrito), errores por campo, activar o desactivar y "sin permiso" sin rol admin; tests de los estados y handlers de las páginas
- [x] 5.5 Botón "Plantillas" en `/envios` (la entrada de Notificaciones del admin) que lleva a `/plantillas`; test de render

## 6. Compose, documentación y verificación

- [x] 6.1 Variables nuevas en `docker-compose.yml` y `.env.example` con valores por defecto que funcionan sin editar archivos; verificar con `docker compose config`
- [x] 6.2 README de notifications y "Cómo levantar y verificar": bandeja SMS, API de plantillas y ejemplo de envío directo con el cliente `identity` (token por client credentials, mail en Mailpit, SMS en `/fake-sms`)
- [x] 6.3 Suite completa de notifications en verde (`uv run pytest` en `services/notifications`) y `ruff check` / `ruff format --check` desde la raíz
- [x] 6.4 Desde un clon limpio y solo con Docker, `docker compose up --build --wait` levanta todo; verificar a mano: crear una plantilla por API, enviar un email y un SMS por envío directo, verlos en Mailpit y `/fake-sms`, detener Mailpit y ver el reintento hasta que vuelve, y consultar los envíos en `/envios`

## Workflow follow-up

- Antes del PR, sincronizar `service/notifications` con dev (PR `feature/notifications/etapa2-notifications-sync-dev`), porque está muy atrás.
- Archivar el change con su entrada en `docs/bitacora.md` y abrir el PR a `service/notifications`.
- Actualizar `.scratch/servicio-de-notificaciones/spec.md` con las decisiones nuevas (cola para envíos directos, plantillas en la base, SMS).
