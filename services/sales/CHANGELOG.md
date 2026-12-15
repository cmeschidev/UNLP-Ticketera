# Changelog de sales

Versionado semántico ([semver.org](https://semver.org/lang/es/)). Generado por el skill `semver` a partir de los commits convencionales que tocaron `services/sales/`.

## [0.3.0] - 2026-12-15

### Funcionalidades

- contratos internos de historial y ventas para recommendations (2115bcf)
- rediseñar mis entradas, compra y entrada con el banner (8d870ed)
- caché de la disponibilidad en Redis con write-through (f068be2)
- sincronizar inventario por consulta individual a catalog (e898fa5)
- cerrar la venta digital una hora antes del evento (ddbecaa)
- confirmación de compra por mail y SMS y "Ver mi compra" con código (bc0078f)
- checkout del comprador invitado con verificación de email (cf3a0a9)
- reserva sin sesión con token de comprador invitado (efab37f)
- consumir la fecha de finalización de Catalog (1d3d036)
- consumir los asientos por fila de Catalog (c064eb5)

### Correcciones

- reintentar el token de servicio para catalog (218a655)

## [0.2.0] - 2026-12-05

### Cambios incompatibles

- eventos reales de catalog sin el evento demo (0292f5e)
- ids de catalog como texto (bd3e6c3)

### Funcionalidades

- owner y moneda tomados del listado de catalog (048d669)
- el organizador tampoco compra entradas (a7f65ef)
- /events como entrada única e inicio por rol (b30bd10)
- admin ve su historial de entradas y no puede comprar (8d03577)
- simplificar el menú de usuario tras probarlo (3a998ae)
- menú de usuario compartido en el header de cada interfaz (59e657b)
- reservas de customer, mis reservas y navegación customer (5702cb0)
- detalle de una entrada sin el código en la URL (6bcd9b3)
- checkout y emisión de entradas (bca4f13)
- reservas atómicas e idempotentes con vencimiento (e82638a)
- inventario local y disponibilidad por evento (b8cb9ae)

### Correcciones

- corregir infracciones de ruff (88ae8d6)
- una clave de checkout por reserva en la página de pago (bed8113)
- actualizar la compra como admin y desde la consulta periódica (e045bad)
- correcciones del linter de ruff (8c3b36c)
