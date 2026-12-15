# .scratch

Issue tracker local del repositorio: specs e issues de trabajo como archivos Markdown, versionados
en git. Las convenciones (una carpeta por feature, `spec.md`, `issues/<NN>-<slug>.md`, línea
`Status:`) están en [`docs/agents/issue-tracker.md`](../docs/agents/issue-tracker.md).

Lo escriben los skills de agentes, por ejemplo `/to-spec`. Es insumo de trabajo: el comportamiento
del sistema se propone e implementa como changes de OpenSpec (`/opsx:propose`).

## Índice

Cada archivo tiene su propia línea `Status:`, que es la que manda. Se actualizaron las
entradas de la entrega de Recommendations e inventario directo el 2026-12-14.

| Carpeta | Tema | Etapa | Estado |
|---|---|---|---|
| [admin-sin-customer](admin-sin-customer/spec.md) | Un admin no es cliente | I | done; issues 01, 02 y 04 done, 03 wontfix |
| [catalog-landing](catalog-landing/spec.md) | Landing de `/events` | I | done |
| [etapa1-catalog-gestion-eventos](etapa1-catalog-gestion-eventos/pruebas.md) | Issues de la auditoría de gestión de eventos | I | 01–04 done (04 verificado en el cierre de la Etapa II) |
| [menu-usuario](menu-usuario/spec.md) | Menú de usuario en el header | I | done (issue 01 done) |
| [navegacion](navegacion/spec.md) | Navegación, inicio por rol y restricción de compra | I | done |
| [sales-integracion-catalog](sales-integracion-catalog/spec.md) | Sales con los eventos de catalog | I y II | 02–06, 08 y 10 done (03 y 08 por HTTP); 01 y 11 a la Etapa III; 07 y 09 fuera de alcance de este cierre |
| [sales-menu-usuario](sales-menu-usuario/spec.md) | Header de sales con el menú de usuario | I | done |
| [solicitudes-de-roles](solicitudes-de-roles/spec.md) | Solicitudes de roles en identity | I | done; la solicitud de `event_owner` desde catalog pasa a la III |
| [dashboard-de-estado](dashboard-de-estado/spec.md) | Dashboard de estado y estadísticas | II y III | II: panel central, estadísticas de identity y notifications y mini dashboard de identity (#288). III: catalog, sales, payments, recommendations, dashboard del owner y mini dashboard de notifications |
| [servicio-de-notificaciones](servicio-de-notificaciones/spec.md) | Notificaciones | II | done; el aviso de cortesías va en la III con `entradas-de-cortesia` |
| [notificaciones-identity](notificaciones-identity/spec.md) | Avisos de identity y recuperación de contraseña | II | done |
| [dataset-eventos-ar](dataset-eventos-ar/spec.md) | Dataset de eventos de Argentina (semillas y corpus de recomendaciones) | II | done (fases 1 y 2) |
| [compra-sin-sesion](compra-sin-sesion/spec.md) | Compra de entradas sin iniciar sesión (comprador invitado) | II | done; issues 01–04 done |
| [simulador-stress](simulador-stress/spec.md) | Simulador y stress test, con la comparación con y sin caché | II y III | II: fase 1 y comparación de caché done. III: fase 2, informe y causa de la demora con las dos cachés |
| [estrategia-de-cache](estrategia-de-cache/spec.md) | Estrategia de caché (listado de catalog y disponibilidad de sales); ver ADR-0003 | II | done; issues: 01, 02 y 03 done (02 con `etapa2-catalog-cache-listado`) |
| [recommendations](recommendations/spec.md) | Recommendations: servicio, contratos y UI de Catalog | II | done; issues 01 y 02 done (02: menos de 2 s sin Redis, PR #296) |
| [nombres-en-redis](nombres-en-redis/spec.md) | Nombres y vida de las claves en Redis; ver ADR-0004 | II | done; issues 01–03 done (#222, #221 y #220; ADR-0004 aceptado) |
| [entradas-de-cortesia](entradas-de-cortesia/spec.md) | Cortesías y transferencia | III | ready-for-agent |
