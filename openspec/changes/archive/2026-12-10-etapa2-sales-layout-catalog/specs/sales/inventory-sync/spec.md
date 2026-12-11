## MODIFIED Requirements

### Requirement: Datos provisorios del listado
Sales SHALL interpretar el inicio en UTC−3, calcular el fin sumando `SALES_DURACION_EVENTO_HORAS`
y la venta desde `inicio_venta` hasta el inicio. SHALL usar `owner_id` o `SALES_OWNER_PROVISORIO_ID`
si falta, y rechazar una `moneda` distinta de `ARS`.

#### Scenario: Fechas del evento
- **GIVEN** un evento con `fecha_inicio` 2026-12-15, `hora_inicio` 20:00 e `inicio_venta`
  2026-11-01T00:00:00Z
- **WHEN** se sincroniza
- **THEN** sales guarda el inicio 2026-12-15T23:00Z, el fin 2026-12-16T02:00Z y la venta desde
  2026-11-01T00:00Z hasta el inicio

#### Scenario: Owner del listado
- **GIVEN** un evento del listado con `owner_id` `00000000-0000-4000-8000-000000000101`
- **WHEN** se compra una entrada de ese evento
- **THEN** sales envía a payments `00000000-0000-4000-8000-000000000101` como owner del evento

#### Scenario: Owner provisorio
- **GIVEN** un evento del listado sin `owner_id` o con `owner_id` vacío
- **WHEN** se sincroniza
- **THEN** sales usa `SALES_OWNER_PROVISORIO_ID` como owner

#### Scenario: Owner que cambia
- **GIVEN** un evento ya sincronizado con el owner provisorio
- **WHEN** el listado empieza a traer su `owner_id`
- **THEN** el ciclo lo cuenta como actualizado y sales guarda el owner nuevo

#### Scenario: Moneda distinta de ARS
- **GIVEN** un evento del listado con `moneda` `USD`
- **WHEN** se sincroniza
- **THEN** sales lo saltea como inválido y sincroniza los demás

#### Scenario: Moneda ausente
- **GIVEN** un evento del listado sin `moneda`, de un catalog anterior a ese campo
- **WHEN** se sincroniza
- **THEN** sales asume `ARS` y lo sincroniza

## ADDED Requirements

### Requirement: Distribución de asientos desde el listado
Sales SHALL generar los asientos de cada sector numerado a partir de su capacidad y
`asientos_por_fila`. Si el campo falta o es `null`, SHALL usar 10. Un valor no nulo que no sea un
entero de 1 a 100 SHALL invalidar la configuración del evento. Sales SHALL ignorar el campo en los
sectores generales.

#### Scenario: Asientos generados con el layout del listado
- **GIVEN** un sector numerado de capacidad 25 y `asientos_por_fila` 5
- **WHEN** se sincroniza
- **THEN** sales tiene 25 asientos: A1..A5, B1..B5, C1..C5, D1..D5 y E1..E5, todos `DISPONIBLE`

#### Scenario: Sector sin asientos por fila
- **GIVEN** un sector numerado de capacidad 25 con `asientos_por_fila` ausente o `null`
- **WHEN** se sincroniza
- **THEN** sales asume 10 asientos por fila y genera A1..A10, B1..B10 y C1..C5, todos `DISPONIBLE`

#### Scenario: Layout inválido
- **GIVEN** un sector numerado con `asientos_por_fila` 0, 101 o de otro tipo
- **WHEN** se sincroniza
- **THEN** sales marca la configuración del evento como inválida y no crea filas para ese evento

#### Scenario: Sector general ignora el layout
- **GIVEN** un sector general con `asientos_por_fila` 20
- **WHEN** se sincroniza
- **THEN** sales no genera asientos para ese sector

#### Scenario: Ids de asiento estables
- **GIVEN** un evento ya sincronizado
- **WHEN** se vuelve a sincronizar sin cambios
- **THEN** cada asiento conserva su id y el resultado es `sin_cambios`
