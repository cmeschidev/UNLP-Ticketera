# Proposal

## Why

Todos los microservicios necesitan autenticar y autorizar requests con los JWT que emite
`identity`, y tienen que hacerlo exactamente de la misma forma: validar la firma con la clave
pública de identity, leer el token desde la cookie compartida o desde el header `Authorization`,
autorizar por roles y renovar el access token vencido. Si cada servicio implementa esto por su
cuenta, las reglas se van a desalinear y cada servicio va a tener sus propios errores de
seguridad. Este change se hace primero porque identity también lo usa para proteger sus propios
endpoints, y el catálogo y las ventas lo necesitan desde su primer endpoint.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf` y cubre la parte de
**autenticación** que comparten los servicios: los tres tipos de usuario (administradores,
event owners y clientes) se distinguen por los roles del token. Además, es el mecanismo de
autenticación que conecta cada servicio a la **bitácora de solicitudes HTTP** (desafío
técnico), que ya prevé un paso de autenticación conectable.

## What Changes

- Nuevo paquete compartido `packages/ticketera-auth` (módulo `ticketera_auth`), miembro del
  workspace uv. No contiene lógica de dominio de ningún servicio.
- Validación de access tokens JWT (RS256): firma, `exp`, `iss` y claims requeridos (`sub`,
  `roles`, `jti`). La clave pública se obtiene del endpoint JWKS de identity y se cachea en
  memoria con un TTL corto; si llega un `kid` desconocido, se vuelve a buscar la clave.
- Lectura del token desde la cookie `access_token` (la que usan las interfaces Reflex) o desde
  `Authorization: Bearer` (para las llamadas entre servicios y los clientes de la API). Si
  vienen los dos, tiene prioridad el header.
- Un mecanismo de autenticación para el middleware de la bitácora de solicitudes de
  `ticketera-logging`: sin token el request es anónimo, con un token inválido o vencido
  responde 401, y en todos los casos registra el `user_id` y el resultado de la autenticación.
- Dependencias de FastAPI para los endpoints: "usuario actual" (opcional u obligatorio) y
  "requiere rol" (403 si el token no tiene el rol). Los roles de negocio son `admin`,
  `event_owner` y `customer`, y los permisos propios de un servicio usan un prefijo
  (`<servicio>:<rol>`).
- Ayuda para las interfaces Reflex: si el access token vence o falta, redirigir a
  `GET /api/v1/auth/refresh?next=<url>` de identity, o a su login si no hay sesión renovable,
  sin usar CORS ni llamadas cruzadas desde el navegador.
- Utilidades de test: generar un par de claves y emitir tokens de prueba, para que cada
  servicio pueda testear su autorización sin levantar identity.
- Configuración por variables de entorno con valores por defecto para uso local (URL del JWKS
  de identity, issuer esperado, TTL del caché de la clave, URL pública de identity para las
  redirecciones).

## Capabilities

### New Capabilities
- `platform/service-auth`: cómo cualquier servicio autentica un request a partir del JWT de
  identity (fuente del token, validación, caché de la clave pública), cómo autoriza por roles
  y cómo una interfaz renueva una sesión vencida por redirección.

### Modified Capabilities
- `platform/http-request-log`: el mecanismo de autenticación conectable puede indicar un
  código de rechazo distinto de 401 (503 cuando no se pueden obtener las claves de identity), y
  el endpoint puede leer el resultado de la autenticación con los datos del usuario, sin volver
  a validar el token. El comportamiento actual (401 por defecto) no cambia.

## Impact

- **Código:** nuevo `packages/ticketera-auth/`, con tests unitarios (validación, roles,
  fuente del token, caché) y de integración contra un servidor JWKS simulado. Extensión
  compatible de `RequestLogMiddleware` y `AuthResult` en `packages/ticketera-logging/`.
- **Dependencias:** una librería de JWT/JOSE con soporte RS256 y JWKS, y `httpx` (ya está en el
  stack) para obtener las claves.
- **Workspace:** se agrega el paquete a la raíz uv y se actualiza `uv.lock`.
- **Servicios:** ninguno lo usa todavía. El primero será `identity` (`etapa1-identity-auth`).
- **Contrato con identity:** fija los nombres de las cookies (`access_token` y
  `refresh_token`), los claims del JWT, el `iss` y las rutas `/api/v1/auth/jwks`,
  `/api/v1/auth/refresh` y el login, que identity debe implementar tal cual.
- **Documentación:** se actualiza la estructura del monorepo en `README.md`.

## Rollback

El paquete es nuevo y ningún servicio depende de él cuando se integra. Para revertirlo se hace
revert del merge en `service/platform`: se quitan el paquete y su entrada del workspace y se
regenera `uv.lock`. Si para ese momento identity u otro servicio ya lo usa, hay que revertir
primero esas integraciones, porque sin el paquete sus endpoints protegidos dejan de funcionar.
