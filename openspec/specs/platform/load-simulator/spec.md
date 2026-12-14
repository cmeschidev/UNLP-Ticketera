# platform/load-simulator Specification

## Purpose
Define el simulador de carga de tiketeAR. Genera actividad repetible sobre las APIs públicas de los
servicios, como lo haría la gente real, para el stress test. Cubre los escenarios de navegación del
catálogo y de alta de usuarios, el identificador de corrida, los umbrales de aceptación, el modo sin
interfaz y el entorno separado en el que corre.

## Requirements

### Requirement: Solo APIs públicas

El simulador SHALL generar carga solo con las APIs HTTP públicas de los servicios, con los mismos tokens que usaría una persona. MUST NOT escribir en las bases de los servicios ni usar credenciales de admin o de servicio en sus escenarios.

#### Scenario: Corrida sin acceso a las bases

- **GIVEN** el simulador configurado solo con las URLs de las APIs de identity, catalog y sales
- **WHEN** corre una corrida completa
- **THEN** todas sus operaciones son requests HTTP a esas APIs y la corrida no necesita credenciales de base de datos

### Requirement: URLs obligatorias

El simulador SHALL leer las URLs de identity, catalog y sales de variables de entorno sin valores por defecto. Si falta alguna, MUST terminar con un error que nombre la variable antes de enviar requests.

#### Scenario: Falta una URL

- **GIVEN** el simulador sin la variable de la URL de sales
- **WHEN** se lo arranca
- **THEN** termina con código distinto de cero, el mensaje nombra la variable faltante y no envió ningún request

### Requirement: Visitante del catálogo

El simulador SHALL tener un usuario simulado anónimo que pide la portada del catálogo, páginas siguientes, búsquedas por texto y el detalle de un evento listado, es decir, su disponibilidad en sales. Una búsqueda sin resultados o una lista vacía MUST NOT contar como falla.

#### Scenario: Navegación con eventos cargados

- **GIVEN** un entorno con eventos publicados
- **WHEN** un visitante ejecuta sus tareas
- **THEN** pide `GET /api/v1/events` de catalog con y sin `q`, y `GET /api/v1/events/{id}/availability` de sales para un id que obtuvo de un listado

#### Scenario: Búsqueda sin resultados

- **GIVEN** un texto de búsqueda que no coincide con ningún evento
- **WHEN** el visitante lo busca y catalog responde 200 con una lista vacía
- **THEN** el request cuenta como éxito y el visitante no pide ningún detalle en esa tarea

#### Scenario: Entorno sin eventos

- **GIVEN** un entorno sin eventos publicados
- **WHEN** un visitante ejecuta sus tareas
- **THEN** los listados cuentan como éxito y no se piden detalles

### Requirement: Términos de búsqueda del dataset

Los textos de búsqueda SHALL salir del dataset de eventos versionado (artistas, lugares y ciudades), más una proporción configurable de textos que no coinciden con ningún evento.

#### Scenario: Términos reales y sin resultados

- **GIVEN** una proporción de búsquedas sin resultados de 0,1
- **WHEN** el simulador elige 1.000 textos de búsqueda
- **THEN** cerca de 100 son textos que no están en el dataset y el resto son artistas, lugares o ciudades del dataset

### Requirement: Cliente nuevo

El simulador SHALL tener un usuario simulado que se registra en identity, inicia sesión, navega como el visitante y consulta sus entradas en sales con su token. Si un request autenticado recibe 401, SHALL iniciar sesión otra vez una sola vez antes de contarlo como falla.

#### Scenario: Alta y navegación

- **GIVEN** un entorno levantado
- **WHEN** un cliente nuevo arranca
- **THEN** `POST /api/v1/auth/register` responde 201, `POST /api/v1/auth/login` responde 200 y sus pedidos a `GET /api/v1/tickets` llevan el token obtenido

#### Scenario: Token vencido

- **GIVEN** un cliente nuevo cuyo token de acceso venció
- **WHEN** `GET /api/v1/tickets` responde 401
- **THEN** el cliente inicia sesión otra vez, repite el pedido con el token nuevo y solo cuenta falla si el segundo intento también falla

#### Scenario: Registro rechazado

- **GIVEN** identity responde 409 o 5xx al registro
- **WHEN** un cliente nuevo arranca
- **THEN** el registro cuenta como falla, ese usuario simulado se detiene y la corrida sigue con los demás

#### Scenario: Muchos registros simultáneos

- **GIVEN** 200 clientes nuevos que arrancan a la vez desde la misma IP en el entorno del simulador
- **WHEN** se registran e inician sesión
- **THEN** cada uno usa un email distinto, ninguno recibe 409 por email repetido ni 429 por el límite de login

### Requirement: Identificador de corrida

Cada corrida SHALL tener un identificador, tomado de `SIM_CORRIDA` o generado al arrancar, y SHALL usarlo en todo lo que crea. Los emails tienen la forma `sim-<corrida>-<n>@example.com`, sobre un dominio reservado que nunca llega a personas reales.

#### Scenario: Corrida con id fijo

- **GIVEN** `SIM_CORRIDA=prueba1`
- **WHEN** la corrida registra usuarios
- **THEN** todos los emails empiezan con `sim-prueba1-` y terminan en `@example.com`

#### Scenario: Dos corridas en el mismo entorno

- **GIVEN** una corrida terminada con id `a1`
- **WHEN** se lanza otra con id `b2` contra el mismo entorno
- **THEN** sus registros no chocan con los de `a1` y sus usuarios se distinguen por el prefijo del email

### Requirement: Errores sin cortar la corrida

Una respuesta de error o un timeout de un servicio SHALL contarse como falla del request en las métricas de la corrida. MUST NOT detener la corrida ni a los demás usuarios simulados.

#### Scenario: Servicio caído durante la corrida

- **GIVEN** una corrida en marcha
- **WHEN** sales deja de responder
- **THEN** los pedidos a sales cuentan como fallas, los pedidos a catalog siguen y la corrida continúa hasta su duración configurada

### Requirement: Umbrales de aceptación

Al terminar, la corrida SHALL comparar el p95 de latencia y la tasa de errores con los umbrales configurados (por defecto 1.000 ms y 1 %), informar el resultado y terminar con código 0 si los cumple o distinto de cero si no.

#### Scenario: Corrida que cumple

- **GIVEN** umbrales de 1.000 ms y 1 %
- **WHEN** la corrida termina con p95 de 300 ms y 0,2 % de errores
- **THEN** informa que pasó y el proceso termina con código 0

#### Scenario: Corrida que no cumple

- **GIVEN** umbrales de 1.000 ms y 1 %
- **WHEN** la corrida termina con 5 % de errores
- **THEN** informa qué umbral no se cumplió, con el valor medido, y el proceso termina con código distinto de cero

#### Scenario: Corrida sin requests

- **GIVEN** una corrida que termina sin haber enviado ningún request
- **WHEN** se evalúan los umbrales
- **THEN** la corrida no pasa y lo informa

### Requirement: Modos de ejecución

El simulador SHALL correr con la interfaz web de Locust, para configurar usuarios, tasa de arranque y duración y ver las métricas, y SHALL correr sin interfaz con usuarios, tasa, duración y pesos fijos por variables, guardando las estadísticas en CSV y HTML.

#### Scenario: Corrida reproducible sin interfaz

- **GIVEN** usuarios, tasa, duración y pesos fijados por variables
- **WHEN** se lanza la corrida sin interfaz
- **THEN** corre esa duración, deja los CSV y el informe HTML con el id de corrida en el nombre y termina con el código de los umbrales

#### Scenario: Pesos configurables

- **GIVEN** pesos de 9 visitantes por cada cliente nuevo
- **WHEN** arrancan 100 usuarios simulados
- **THEN** cerca de 90 son visitantes y cerca de 10 son clientes nuevos

### Requirement: Entorno separado

El simulador SHALL ser un servicio del compose bajo el perfil `simulador`, fuera del arranque por defecto. Se documenta para un proyecto propio con un archivo de entorno que corre los puertos y sube el límite de login por IP. La interfaz web MUST publicarse solo en `127.0.0.1`.

#### Scenario: Arranque por defecto

- **GIVEN** el compose del repositorio
- **WHEN** se corre `docker compose up` sin perfiles
- **THEN** el simulador no se crea

#### Scenario: Entorno del simulador

- **GIVEN** el archivo de entorno de ejemplo del simulador y el proyecto `ticketera-sim`
- **WHEN** se levanta el sistema con el perfil `simulador`
- **THEN** sus puertos no chocan con el entorno de trabajo, la interfaz de Locust responde en `127.0.0.1` y el entorno se borra con `docker compose -p ticketera-sim down -v` sin tocar los volúmenes de `ticketera`
