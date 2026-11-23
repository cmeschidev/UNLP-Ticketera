# Spec Delta

## MODIFIED Requirements

### Requirement: Página del evento
La página `/eventos/{evento_id}` de la interfaz de sales SHALL ser pública y mostrar el nombre,
las fechas y el estado de venta del evento y, por sector, su tipo, precio y disponibles; en los
numerados, el plano de asientos por fila con su estado. Solo cuando el evento está a la venta
SHALL ofrecer la selección de asientos `DISPONIBLE` y de cantidades generales para reservar.

#### Scenario: Evento a la venta
- **WHEN** se abre `http://localhost:3003/eventos/{id del evento demo}` sin sesión
- **THEN** la página muestra "Platea" con la grilla de 50 asientos y "Campo" con 200 disponibles,
  sin redirigir al login

#### Scenario: Estados de los asientos
- **GIVEN** un sector numerado con asientos en los tres estados
- **WHEN** se abre la página
- **THEN** cada asiento se distingue por su estado con una leyenda que no depende solo del color

#### Scenario: Evento que no está a la venta
- **GIVEN** un evento `CANCELADO`
- **WHEN** se abre su página
- **THEN** muestra el aviso "Evento cancelado" junto con la disponibilidad

#### Scenario: Evento inexistente
- **WHEN** se abre `/eventos/999999` o `/eventos/abc`
- **THEN** la página muestra "Evento no encontrado"

#### Scenario: Selección solo de lugares disponibles
- **GIVEN** un evento a la venta con asientos `DISPONIBLE`, `RESERVADO` y `VENDIDO`
- **WHEN** se abre la página
- **THEN** solo los asientos `DISPONIBLE` se pueden seleccionar, la cantidad de cada sector
  general no supera sus disponibles, y la página muestra el total de la selección

#### Scenario: Sin acción de reserva
- **GIVEN** un evento cuya venta no empezó, terminó, o que está suspendido o cancelado
- **WHEN** se abre su página
- **THEN** no hay ningún control que seleccione lugares ni cree una reserva
