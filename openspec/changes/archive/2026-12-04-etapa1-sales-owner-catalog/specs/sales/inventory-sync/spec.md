## MODIFIED Requirements

### Requirement: Datos provisorios del listado
Mientras catalog no los publique, sales SHALL completar: el inicio en hora de Argentina (UTC−3);
el fin, inicio + `SALES_DURACION_EVENTO_HORAS`; la venta, de `inicio_venta` al inicio; y los asientos
de un sector numerado, generados desde su capacidad. El owner SHALL ser el `owner_id` del listado, o
`SALES_OWNER_PROVISORIO_ID` si falta. Un evento con `moneda` distinta de `ARS` SHALL saltearse como
inválido.

#### Scenario: Fechas del evento
- **GIVEN** un evento con `fecha_inicio` 2026-12-15, `hora_inicio` 20:00 e `inicio_venta`
  2026-11-01T00:00:00Z
- **WHEN** se sincroniza
- **THEN** sales guarda el inicio 2026-12-15T23:00Z, el fin 2026-12-16T02:00Z y la venta desde
  2026-11-01T00:00Z hasta el inicio

#### Scenario: Asientos generados
- **GIVEN** un sector numerado de capacidad 25
- **WHEN** se sincroniza
- **THEN** sales tiene 25 asientos: A1..A10, B1..B10 y C1..C5, todos `DISPONIBLE`

#### Scenario: Ids de asiento estables
- **GIVEN** un evento ya sincronizado
- **WHEN** se vuelve a sincronizar sin cambios
- **THEN** cada asiento conserva su id y el resultado es `sin_cambios`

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
