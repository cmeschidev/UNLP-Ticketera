# Proposal

## Why

Hoy identity solo emite tokens para usuarios que hacen login. Los microservicios no tienen cómo
identificarse entre sí: sales va a tener que crear intentos de pago en payments y la página de
simulación de payments va a llamar a su propia API como si fuera sales, y ninguno de los dos es un
usuario. Sin un token propio, esos endpoints internos quedarían abiertos o habría que reutilizar
credenciales de una persona.

## What Changes

- Clientes de servicio en identity: cada servicio que llama a otro (`sales`,
  `payments-simulador`) se declara por variables de entorno con su secreto y sus roles de
  servicio. identity los sincroniza al arrancar y guarda solo el hash del secreto.
- Endpoint `POST /api/v1/oauth/token` con el grant `client_credentials` de OAuth 2.0: con un
  `client_id` y su secreto, identity emite un access token RS256 firmado con la misma clave que
  los tokens de usuario.
- El token de servicio tiene `sub` `svc:<client_id>`, los roles del cliente, `token_use`
  `service` y una vigencia corta (5 minutos por defecto). No tiene refresh token.
- Un cliente de servicio solo puede tener roles con prefijo de servicio (`payments:client`,
  `catalog:reader`), nunca `admin`, `event_owner` ni `customer`.
- Límite de intentos fallidos por cliente e IP, como el login.
- `docker-compose.yml` y `.env.example` declaran los clientes `sales` y `payments-simulador`
  con secretos de desarrollo por defecto.

## Etapa y requisitos

Etapa I (Core) de `docs/requerimientos.pdf`: "autenticación" y "compra de tickets". La compra
necesita que sales y payments se comuniquen por su API con identidad verificable, sin
compartir credenciales de usuarios.

## Capabilities

### New Capabilities
- `identity/service-clients`: alta de clientes de servicio por configuración, emisión de tokens
  de servicio con client credentials, sus claims, sus roles permitidos y el límite de intentos.

### Modified Capabilities
- Ninguna. Los tokens de usuario, el login y la gestión de roles de usuarios no cambian.

## Impact

- **identity:** entidad y tabla nuevas para clientes de servicio (migración en el schema
  `identity`), caso de uso de emisión, endpoint nuevo en la API y sincronización al arrancar.
- **Demás servicios:** pueden pedir tokens de servicio. Cómo los piden, los cachean y cómo un
  endpoint exige un token de servicio lo resuelve `etapa1-platform-service-tokens` en
  `ticketera-auth`, que depende de este change.
- **payments:** `etapa1-payments-core` usa el cliente `payments-simulador` y exige el rol
  `payments:client`.
- **Configuración:** variables nuevas `SERVICE_CLIENTS`, `SERVICE_CLIENT_<ID>_SECRET`,
  `SERVICE_CLIENT_<ID>_ROLES` y `SERVICE_TOKEN_TTL_SECONDS`, todas con default para el compose
  local.
- **Plan de rollback:** revertir el merge del change. La migración tiene `downgrade`, que borra
  la tabla de clientes de servicio. Los tokens de servicio ya emitidos vencen solos en minutos y
  ningún token de usuario se ve afectado. Antes hay que revertir los changes que consumen tokens
  de servicio (`etapa1-platform-service-tokens` y `etapa1-payments-core`), o sus llamadas
  internas empiezan a recibir 401.
