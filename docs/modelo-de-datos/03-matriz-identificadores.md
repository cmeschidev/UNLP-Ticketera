# 03 — Matriz de identificadores

La columna “Canónico propuesto” es **PROPUESTA PENDIENTE DE APROBACIÓN**. No autoriza renombrar
columnas, campos JSON ni contratos. Las demás columnas describen lo que efectivamente existe.

## Matriz principal

| Concepto | Canónico propuesto | Identity | Catalog | Sales | Payments | Plataforma / compartido | Estado y acción pendiente |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Usuario de negocio | `user_id` en contrato; `usuario_id` en BD legada | `usuario.id` `VARCHAR(36)`; `usuario_rol.usuario_id`; `sesion_refresh.usuario_id`; JWT `sub` | `organizador_id` planeado, texto sin FK | `SesionOut.user_id`; `InicioState.usuario_id` | `cliente_id` del comprador; `Principal.user_id`; `log_entry.user_id` | `Principal.user_id`, `SesionOut.user_id`, logs | **IMPLEMENTADO EN DEV** salvo `organizador_id`, que es **PLANIFICADO EN OPENSPEC**. Publicar glosario; no renombrar lo implementado. |
| Evento de negocio | `evento_id` | — | `Evento.id` en dominio feature; tabla planeada `evento.id` | — | `evento_id` `VARCHAR(64)` en `intento_pago`, `asiento`, `retencion_evento`, `liquidacion_linea`; DTO `evento_id` | ejemplos en specs | Dominio: **IMPLEMENTADO SOLO EN FEATURE**. Tabla: **PLANIFICADO EN OPENSPEC**. Pagos: **IMPLEMENTADO EN DEV**. Decidir relación entre longitud 36 y 64. |
| Evento de mensaje / outbox | `event_id` | `outbox.event_id` `VARCHAR(36)` | — | — | `outbox.event_id` `VARCHAR(36)`; `EventoDominio.event_id` | `openspec/config.yaml:97-104` | **IMPLEMENTADO EN DEV**. Mantener separado de `evento_id`. |
| Organizador / owner | Sin canónico confirmado | rol de negocio `event_owner` | `organizador_id` planeado, `VARCHAR(36)` | — | `owner_id` `VARCHAR(64)` | roles en tokens | **No se declara equivalencia**. Decidir antes de avanzar con la tabla `evento`. |
| Comprador | `user_id` en contrato | `sub` del JWT | — | sesión | `cliente_id` `VARCHAR(64)` | `Principal.user_id` | **IMPLEMENTADO EN DEV**. Documentar que `cliente_id` es el comprador dentro de payments. |
| Orden | `orden_id` | — | — | Sin tabla ni spec de dominio | `intento_pago.orden_id` `VARCHAR(128)` UNIQUE; DTO `orden_id` | eventos `payments.pago.*` incluyen `orden_id` en `data` | **IMPLEMENTADO EN DEV solo en payments**. Definir productor real en sales y confirmar UNIQUE. |
| Intento de pago | `intento_id` | — | — | — | `intento_pago.id`, `cobro.intento_id`, `bitacora_intento.intento_id`, `outbox.intento_id` | — | **IMPLEMENTADO EN DEV**. Mantener; aclarar que varias tablas no tienen FK. |
| Cliente de servicio | `client_id` | `cliente_servicio.client_id` `VARCHAR(64)`; `sub=svc:<client_id>` | — | token de servicio | token de servicio con rol `payments:client`; `sub=svc:<client_id>` | `SERVICE_CLIENT_ID`, `SERVICE_CLIENTS` | **IMPLEMENTADO EN DEV**. No confundir con `cliente_id` comprador. |
| Sector | `id` local; `sector_id` solo si se referencia | — | `Sector.id` en dominio feature; tabla planeada `sector.id` | — | — | — | Dominio **IMPLEMENTADO SOLO EN FEATURE**; tabla **PLANIFICADO EN OPENSPEC**. Definir `sector_id` solo si sales lo necesita. |
| Request | `request_id` | `outbox.request_id` | — | — | `outbox.request_id`; `log_entry.request_id` | `X-Request-ID`, bitácora HTTP | **IMPLEMENTADO EN DEV**. Mantener. |
| Idempotencia | `Idempotency-Key` / `clave` | — | — | — | `idempotencia.clave`; `fake_gw_cobro.clave_idempotencia` | `openspec/config.yaml:118-121` | **IMPLEMENTADO EN DEV**. Documentar los dos nombres según la capa. |

## Detalle de usuario e identidad

| Nombre | Dónde aparece | Tipo / forma | Estado | Significado verificado |
| --- | --- | --- | --- | --- |
| `usuario.id` | `services/identity/identity/infrastructure/models.py:24` | `VARCHAR(36)`, UUID4 en `domain/usuario.py:48-51` | IMPLEMENTADO EN DEV | PK de la cuenta en identity. |
| `usuario_id` | `usuario_rol`, `sesion_refresh` y SQL del repositorio | `VARCHAR(36)` | IMPLEMENTADO EN DEV | FK local de identity al `usuario.id`. |
| `sub` | JWT emitido por `services/identity/identity/infrastructure/security.py:142-158` | string | IMPLEMENTADO EN DEV | Recibe el `usuario_id` para tokens de usuario; `svc:<client_id>` para tokens de servicio. |
| `Principal.user_id` | `packages/ticketera-auth/src/ticketera_auth/validation.py:130-142` | string | IMPLEMENTADO EN DEV | Copia del claim `sub`; con token de servicio vale `svc:<client_id>`. |
| `SesionOut.user_id` | DTOs `SesionOut` de catalog, sales y payments | string | IMPLEMENTADO EN DEV | Valor expuesto al cliente desde `Principal.user_id`. |
| `log_entry.user_id` | `packages/ticketera-logging/src/ticketera_logging/db.py:45` | `VARCHAR` nullable | IMPLEMENTADO EN DEV | Contexto de logging; no es FK. |

No existe una columna `user_id` en las tablas de identity. La diferencia entre `usuario_id` en BD y
`user_id` en contrato es una diferencia de capa, documentada, no un error a corregir sin consenso.

## Longitudes observadas

| Longitud | Ejemplos | Estado |
| ---: | --- | --- |
| 36 | `usuario.id`, `sesion_refresh.id`, `refresh_token.id`, `outbox.event_id`, `intento_pago.id`, `cobro.id`, `transaccion.id`, `liquidacion.id`, `evento.id` planeado, `sector.id` planeado | Implementado en dev / planeado en Catalog |
| 64 | `cliente_servicio.client_id`, `intento_pago.cliente_id`, `owner_id`, `evento_id` en payments | IMPLEMENTADO EN DEV |
| 128 | `intento_pago.orden_id`, `outbox.request_id` y `stream` | IMPLEMENTADO EN DEV |

No hay una regla vigente que unifique estas longitudes. La diferencia 36/64 para IDs de evento es
un tema pendiente, no una autorización para reducir columnas existentes.

## Convención cerrada dentro del change de Catalog

Aplica solo a `feature/catalog/etapa1-catalog-listar-eventos`, no al resto del sistema:

- Dominio, caso de uso y repositorio en español: `Evento`, `Sector`, `ListarEventos`,
  `RepositorioEventos`.
- DTOs en español: `EventoOut`, `SectorOut`, `PaginaEventos`.
- Campos JSON del evento en español: `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`,
  `direccion`, `inicio_venta`, `precio_desde`, `sectores`.
- Envoltura de paginación: `items`, `page`, `size`, `total`.
- Rutas técnicas en inglés: `GET /api/v1/events` y `/events`; tag `events`.

Fuente: `openspec/changes/etapa1-catalog-listar-eventos/design.md:45-65` y
`openspec/changes/etapa1-catalog-listar-eventos/tasks.md:12-24`, ambos en la rama de feature.
