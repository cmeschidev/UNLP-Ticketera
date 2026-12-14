## ADDED Requirements

### Requirement: Carga opcional del dataset de eventos

Con el sistema levantado, el contenedor de aprovisionamiento SHALL cargar el dataset de eventos de
Argentina con `docker compose run --rm db-init cargar-eventos <opciones>`, sin servicios nuevos ni editar
archivos, y con las mismas opciones que el comando del paquete. La carga MUST NOT correr al levantar el
sistema.

#### Scenario: Carga del dataset completo

- **GIVEN** el sistema levantado con `docker compose up --build --wait` y los valores por defecto
- **WHEN** se ejecuta `docker compose run --rm db-init cargar-eventos --todos`
- **THEN** el comando termina con código 0 y un resumen sin eventos fallidos
- **AND** los eventos publicados aparecen en `http://localhost:3002/events`, junto a los datos demo

#### Scenario: El arranque no carga eventos

- **GIVEN** un clon limpio
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** el contenedor de aprovisionamiento termina con código 0 sin crear owners ni eventos del dataset
- **AND** catalog tiene solo sus datos demo

#### Scenario: Sistema sin levantar

- **GIVEN** identity y catalog detenidos
- **WHEN** se ejecuta `docker compose run --rm db-init cargar-eventos --todos`
- **THEN** el comando termina con un código distinto de 0 y un mensaje que explica que no pudo iniciar
  sesión, sin crear nada

### Requirement: Registros persistentes de las corridas de carga

Los registros de las corridas de carga del dataset SHALL persistir entre ejecuciones del contenedor en un
volumen del compose, para reanudarlas sin duplicar, y SHALL borrarse con `docker compose down -v`.

#### Scenario: Repetir la misma corrida

- **GIVEN** una carga terminada con `--corrida demo`
- **WHEN** se ejecuta otra vez `docker compose run --rm db-init cargar-eventos --todos --corrida demo`
- **THEN** el resumen informa todos los eventos como salteados y no se crean owners ni eventos nuevos

#### Scenario: Dos cargas simultáneas con la misma corrida

- **GIVEN** una carga con `--corrida demo` en curso en un contenedor
- **WHEN** se lanza la misma carga en otro contenedor
- **THEN** el segundo termina enseguida con un error que dice que la corrida está en uso, sin crear nada

#### Scenario: Reset borra los registros

- **GIVEN** una carga terminada con `--corrida demo`
- **WHEN** se ejecuta `docker compose down -v`, luego `docker compose up --build --wait` y otra vez la carga
  con `--corrida demo`
- **THEN** la carga crea de nuevo los owners y los eventos, sin salteados
