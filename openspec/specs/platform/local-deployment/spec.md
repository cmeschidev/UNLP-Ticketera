# platform/local-deployment Specification

## Purpose

Permite que cualquier persona, incluido el cliente, levante el sistema completo de la Ticketera en su propia PC solo con Docker, con un único comando, sin editar archivos, y lo vuelva a dejar limpio.

## Requirements

### Requirement: Arranque completo con un solo comando
El sistema SHALL levantarse completo desde un clon limpio del repositorio con `docker compose up --build`, en una máquina que solo tenga Docker instalado, sin crear ni editar ningún archivo.

#### Scenario: Clon limpio solo con Docker
- **GIVEN** una máquina con Docker y sin Python, uv ni PostgreSQL instalados, y un clon limpio del repositorio sin `.env`
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** el comando termina con éxito y todos los contenedores de larga duración quedan en estado `healthy`
- **AND** los contenedores de ejecución única terminan con código 0

### Requirement: Configuración con valores por defecto
Toda variable que use el compose SHALL tener un valor por defecto válido para uso local, y SHALL poder cambiarse definiéndola en un archivo `.env` en la raíz.

#### Scenario: Cambio de puerto ocupado
- **GIVEN** una máquina donde el puerto 5432 ya está en uso
- **WHEN** se define `POSTGRES_PORT=5433` en `.env` y se ejecuta `docker compose up --build --wait`
- **THEN** el sistema levanta sin errores y PostgreSQL queda accesible desde la máquina en el puerto 5433

### Requirement: Redis disponible
El compose SHALL incluir una instancia Redis que reporta cuándo está lista y acepta conexiones desde los servicios y desde la máquina en un puerto documentado.

#### Scenario: Redis listo
- **GIVEN** el sistema levantado con los valores por defecto
- **WHEN** se ejecuta `redis-cli -p 6379 ping` desde la máquina o desde otro contenedor de la red del compose
- **THEN** la respuesta es `PONG`

### Requirement: Aprovisionamiento automático de los servicios declarados
Al levantar el sistema, un contenedor de ejecución única SHALL aprovisionar el usuario y el schema de cada servicio de la lista configurada en `SERVICES`, y SHALL hacerlo de forma idempotente en cada arranque.

#### Scenario: Primer arranque
- **GIVEN** `SERVICES=demo_a,demo_b` y una base sin esos servicios
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** existen los usuarios y los schemas `demo_a` y `demo_b`, y el contenedor de aprovisionamiento termina con código 0

#### Scenario: Reinicio con datos existentes
- **GIVEN** el sistema ya levantado una vez, con datos en el schema `demo_a`
- **WHEN** se ejecuta `docker compose down` y luego `docker compose up --build --wait`
- **THEN** el aprovisionamiento termina con código 0 y los datos de `demo_a` siguen intactos

#### Scenario: Sin servicios declarados
- **GIVEN** `SERVICES` vacío
- **WHEN** se levanta el sistema
- **THEN** el aprovisionamiento termina con código 0 sin crear usuarios ni schemas

### Requirement: Orden de arranque por estado de salud
Un contenedor que depende de otro SHALL arrancar solo cuando su dependencia está `healthy` o, si es de ejecución única, cuando terminó con éxito; si el aprovisionamiento falla, los contenedores que dependen de él MUST NOT arrancar.

#### Scenario: Aprovisionamiento espera a la base
- **GIVEN** un clon limpio
- **WHEN** se ejecuta `docker compose up --build`
- **THEN** el aprovisionamiento comienza recién cuando PostgreSQL está `healthy`

#### Scenario: Falla del aprovisionamiento
- **GIVEN** `SERVICES` con un nombre inválido
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** el aprovisionamiento termina con error, el comando falla, y el log del contenedor indica qué nombre es inválido

### Requirement: Reset completo
El sistema SHALL poder detenerse y eliminarse por completo, incluidos sus datos, con un único comando, y volver a levantarse desde cero.

#### Scenario: Reset y nuevo arranque
- **GIVEN** el sistema levantado con datos en PostgreSQL y Redis
- **WHEN** se ejecuta `docker compose down -v` y luego `docker compose up --build --wait`
- **THEN** no quedan los datos anteriores y el sistema levanta como en un clon limpio

### Requirement: Instrucciones de arranque y verificación
El `README.md` SHALL tener una sección "Cómo levantar y verificar" con los requisitos, el comando de arranque, la tabla de puertos y URLs, los pasos para verificar que el sistema funciona y el comando de reset.

#### Scenario: Seguir el README
- **GIVEN** una persona que solo tiene Docker y el README
- **WHEN** ejecuta los pasos de "Cómo levantar y verificar" tal como están escritos
- **THEN** cada paso produce el resultado que el README describe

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
