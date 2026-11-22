# Proposal

## Why

Con `etapa1-identity-service-clients`, identity emite tokens de servicio. Para que los servicios
los usen falta lo común a todos:
- pedirlos y cachearlos sin repetir el código en cada servicio;
- adjuntarlos a las llamadas HTTP;
- que un endpoint pueda exigir que quien llama sea un servicio y no una persona.

Además, hoy `ticketera-auth` aceptaría un token de servicio en cualquier endpoint de usuario,
porque solo mira los roles.

## What Changes

- `ticketera-auth` distingue el tipo de token por el claim `token_use`: sin claim (o `user`) es un
  token de usuario, `service` es de servicio y cualquier otro valor es inválido.
- Los endpoints y páginas de usuario existentes rechazan los tokens de servicio con 403.
- Dependencia nueva para endpoints exclusivos de servicios, que exige un token de servicio con
  alguno de los roles indicados.
- Forma de declarar endpoints que aceptan usuarios y servicios (por ejemplo, `admin` o
  `catalog:reader`).
- Un token de servicio que llega en la cookie se rechaza: los servicios solo usan el header.
- Cliente de tokens de servicio para las llamadas salientes:
  - pide el token a identity con client credentials y lo cachea;
  - lo renueva antes de que venza y hace un solo pedido aunque haya muchas llamadas
    simultáneas;
  - lo adjunta a los requests de httpx;
  - ante un 401 del destino renueva el token y reintenta una vez.
- Helpers de prueba para emitir tokens de servicio sin identity.

## Etapa y requisitos

Etapa I (Core) de `docs/requerimientos.pdf`: "autenticación" y "compra de tickets". Es la base
para que sales y payments (y luego catalog) se llamen entre sí de forma autenticada.

## Capabilities

### New Capabilities
- Ninguna.

### Modified Capabilities
- `platform/service-auth`: agrega el tipo de token (usuario o servicio), los endpoints exclusivos
  de servicios, el rechazo de tokens de servicio en endpoints, páginas y cookies de usuario, y el
  cliente de tokens de servicio para llamadas salientes.

## Impact

- **`packages/ticketera-auth`:** `Principal` con el tipo de token, `TokenValidator`,
  dependencias de FastAPI, `resolve_page_session`, configuración nueva y módulo de cliente de
  tokens. Agrega la dependencia `httpx`, que ya es el cliente HTTP del stack.
- **Servicios existentes (identity, catalog, sales, payments):** no cambian su código. Sus
  endpoints de usuario pasan a rechazar tokens de servicio, que hoy nadie emite todavía. Se corre
  su suite de tests para confirmarlo.
- **Configuración:** variables nuevas `SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET` y
  `AUTH_TOKEN_URL`, opcionales: solo las necesita el servicio que hace llamadas salientes.
- **Depende de** `etapa1-identity-service-clients` para la prueba de punta a punta. Los tests del
  paquete usan tokens de prueba y un identity simulado.
- **Plan de rollback:** revertir el merge. El paquete vuelve a no distinguir tipos de token. Antes
  hay que revertir `etapa1-payments-core`, que usa el cliente de tokens y la dependencia de
  servicios.
