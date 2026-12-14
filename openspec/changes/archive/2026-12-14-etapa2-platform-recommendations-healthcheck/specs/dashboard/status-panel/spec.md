## ADDED Requirements

### Requirement: Todos los servicios del compose en el panel

En el compose, el dashboard SHALL mostrar a todos los servicios del sistema: identity, catalog, sales, payments, notifications y recommendations. El cliente de servicio `dashboard` MUST tener `<servicio>:stats_reader` para cada uno. Un servicio que todavía no publica estadísticas MUST mostrarse con su salud y "todavía no publica estadísticas".

#### Scenario: Recommendations en el panel

- **GIVEN** el sistema levantado con `docker compose up --build --wait` y la configuración por defecto
- **WHEN** el admin abre el panel
- **THEN** ve seis servicios, y `recommendations` aparece disponible con `postgres` en `ok` y "todavía no publica estadísticas"

#### Scenario: Recommendations caído

- **GIVEN** el contenedor `recommendations` detenido
- **WHEN** el admin refresca el panel
- **THEN** `recommendations` aparece no disponible con su motivo y los otros cinco siguen completos

#### Scenario: Pedidos simultáneos con recommendations

- **GIVEN** la configuración por defecto
- **WHEN** llegan dos pedidos del panel al mismo tiempo
- **THEN** los dos reciben los seis servicios y a recommendations se lo consulta una sola vez por la caché
