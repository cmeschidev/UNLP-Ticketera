# platform/service-databases Specification

## Purpose

Provee la base PostgreSQL local y el aprovisionamiento de un schema y un usuario aislados por microservicio, de modo que cada servicio sea dueño exclusivo de sus datos y pueda migrarse a una base propia sin cambios de código.

## Requirements

### Requirement: Base PostgreSQL local en contenedor
El repositorio SHALL proveer una instancia PostgreSQL local que se levanta con Docker Compose, persiste sus datos entre reinicios y reporta cuándo está lista para aceptar conexiones.

#### Scenario: Levantar la base
- **GIVEN** Docker instalado y un clon del repositorio sin `.env`
- **WHEN** se ejecuta `docker compose up -d db`
- **THEN** el contenedor de PostgreSQL queda en estado `healthy` y acepta conexiones con las credenciales de administrador por defecto documentadas en `.env.example`

#### Scenario: Persistencia entre reinicios
- **GIVEN** una base levantada con datos ya creados
- **WHEN** se ejecuta `docker compose down` y luego `docker compose up -d`
- **THEN** los datos siguen presentes

### Requirement: Aprovisionamiento de un servicio
El aprovisionamiento SHALL crear, para un nombre de servicio dado, un usuario de base de datos y un schema con ese mismo nombre, siendo ese usuario el dueño del schema, y SHALL informar el `DATABASE_URL` que el servicio debe usar.

#### Scenario: Aprovisionar un servicio nuevo
- **GIVEN** la base local levantada y sin el servicio `identity`
- **WHEN** se aprovisiona el servicio `identity`
- **THEN** existen el usuario `identity` y el schema `identity`, cuyo dueño es ese usuario
- **AND** se informa un `DATABASE_URL` con el que el usuario `identity` puede conectarse

#### Scenario: Nombre de servicio inválido
- **GIVEN** la base local levantada
- **WHEN** se intenta aprovisionar un servicio con un nombre que no es un identificador en minúsculas (por ejemplo `Identity-Svc` o `x; DROP`)
- **THEN** el aprovisionamiento se rechaza con un mensaje de error y no se modifica la base

### Requirement: Aprovisionamiento idempotente
Aprovisionar un servicio que ya existe SHALL terminar sin error y sin borrar ni alterar los datos existentes del schema.

#### Scenario: Reaprovisionar un servicio existente
- **GIVEN** el servicio `identity` ya aprovisionado y con tablas con datos en su schema
- **WHEN** se lo aprovisiona nuevamente
- **THEN** el comando termina con éxito y las tablas y sus datos siguen intactos

### Requirement: Aislamiento entre servicios
El usuario de un servicio MUST NOT poder leer, escribir ni crear objetos en el schema de otro servicio ni en el schema `public`.

#### Scenario: Acceso a otro schema denegado
- **GIVEN** los servicios `identity` y `eventos` aprovisionados
- **WHEN** el usuario `eventos` intenta leer una tabla del schema `identity`
- **THEN** la base rechaza la operación por falta de permisos

#### Scenario: Creación en public denegada
- **GIVEN** el servicio `eventos` aprovisionado
- **WHEN** el usuario `eventos` intenta crear una tabla en el schema `public`
- **THEN** la base rechaza la operación por falta de permisos

### Requirement: Schema propio como destino por defecto
Las tablas que un servicio crea sin indicar schema, incluida la tabla de versiones de migraciones, SHALL quedar en el schema propio del servicio.

#### Scenario: Tabla creada sin schema explícito
- **GIVEN** el servicio `identity` aprovisionado y conectado con su `DATABASE_URL`
- **WHEN** crea una tabla sin calificarla con un schema
- **THEN** la tabla queda dentro del schema `identity`

### Requirement: Desaprovisionamiento de un servicio
El aprovisionamiento SHALL ofrecer la operación inversa, que elimina el schema de un servicio con todo su contenido y su usuario, y SHALL exigir una confirmación explícita antes de ejecutarla.

#### Scenario: Eliminar un servicio con confirmación
- **GIVEN** el servicio `eventos` aprovisionado
- **WHEN** se ejecuta el desaprovisionamiento de `eventos` con la confirmación explícita
- **THEN** el schema `eventos` y el usuario `eventos` dejan de existir y los demás schemas no se modifican

#### Scenario: Eliminar sin confirmación
- **GIVEN** el servicio `eventos` aprovisionado
- **WHEN** se ejecuta el desaprovisionamiento sin la confirmación explícita
- **THEN** la operación se rechaza y no se modifica la base

### Requirement: Ubicación de la base configurable por servicio
Cada servicio SHALL obtener su conexión únicamente de su propio `DATABASE_URL`, de modo que apuntarlo a la base compartida o a una base dedicada no requiera cambios de código.

#### Scenario: Servicio en una base dedicada
- **GIVEN** un servicio aprovisionado en una instancia PostgreSQL distinta de la local
- **WHEN** se cambia su `DATABASE_URL` para apuntar a esa instancia
- **THEN** el servicio funciona sin modificaciones en su código
