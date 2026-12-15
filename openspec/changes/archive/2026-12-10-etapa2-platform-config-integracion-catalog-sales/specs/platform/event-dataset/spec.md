## MODIFIED Requirements

### Requirement: Sectores válidos

En cada evento, la suma de las capacidades de los sectores SHALL NOT superar la capacidad del lugar. Un
sector numerado del dataset SHALL tener 10 asientos por fila y hasta 10.000 asientos. Un sector no
numerado SHALL tener hasta 100.000 de cupo.

#### Scenario: Dataset versionado válido

- **GIVEN** el SQLite versionado en el repositorio
- **WHEN** se verifican todas las reglas de calidad
- **THEN** ninguna falla

#### Scenario: Instantánea con un sector que excede el lugar

- **GIVEN** una instantánea con un evento cuyos sectores suman más que la capacidad de su lugar
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla, nombra el evento y la regla incumplida, y no escribe el SQLite
