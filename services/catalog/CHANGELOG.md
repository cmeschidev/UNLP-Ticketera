# Changelog de catalog

Versionado semántico ([semver.org](https://semver.org/lang/es/)). Generado por el skill `semver` a partir de los commits convencionales que tocaron `services/catalog/`.

## [0.3.0] - 2026-12-15

### Funcionalidades

- cachear el listado público de eventos en Redis (d4ea50e)
- mostrar recomendaciones en la landing (764a9df)
- localidad estructurada en eventos (b064692)
- exponer lugar e imágenes en la consulta individual de eventos (1b842b2)
- exponer configuración de inventario en la consulta individual (6863214)
- incorporar consulta individual de eventos publicados (86f6809)
- incorporar fecha y hora de finalización de eventos (4cae507)
- publicar layouts variables y notificar a Sales (0f0a291)
- gestionar sectores y asientos de eventos (7b3b6de)

## [0.2.0] - 2026-12-05

### Funcionalidades

- owner demo en la semilla, y owner_id y moneda en el listado (3c6e75e)
- landing de /events con búsqueda, tipo de evento e imágenes (1400305)
- la landing de /events va sin fondo de trama (a710fc5)
- fondo de boletos en las páginas y logo-boleto (1df8b64)
- gestión de eventos del organizador en la interfaz (17b8494)
- /events como entrada única e inicio por rol (b30bd10)
- exponer API de gestión de eventos (6785384)
- gestionar eventos con publicación atómica (4c8ee46)
- simplificar el menú de usuario tras probarlo (3a998ae)
- menú de usuario compartido en el header de cada interfaz (59e657b)
- UI customer y navegación (pendiente sync assets Platform) (d311343)
- implementar dominio y persistencia de gestion de eventos (b61195e)
- implementar interfaz publica de eventos (ad8f6a8)
- agregar manejo seguro de errores API (8df9b44)
- implementar API de listado de eventos (5a89236)
- implementar repositorio SQL de eventos (d57664a)
- agregar semilla demo idempotente de eventos (fc6a6bc)
- implementar modelos SQLModel de eventos y sectores (0f1bfdc)
- implementar caso de uso ListarEventos (d36731f)
- implementar dominio de eventos y sectores (438d29e)

### Correcciones

- el buscador de /events navega al enviar (d76b7d6)
- header común en las páginas de owner y "Mis eventos" en el menú (485224c)
- actualizar tests de integración para eventos demo adicionales (187386d)
- corregir infracciones de ruff (b602c2d)
- unificar identificador de eventos como owner_id (2eeee89)
- correcciones del linter de ruff (8c3b36c)
