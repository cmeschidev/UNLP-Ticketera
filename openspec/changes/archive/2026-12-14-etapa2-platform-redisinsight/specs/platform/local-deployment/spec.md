## ADDED Requirements

### Requirement: Inspector de Redis opcional
El compose SHALL incluir una herramienta gráfica para inspeccionar el Redis del sistema que no arranca con `docker compose up`. SHALL arrancar con el perfil `herramientas`, quedar `healthy` y servir su interfaz en `http://localhost:5540`. El puerto SHALL poder cambiarse con `REDISINSIGHT_PORT`.

#### Scenario: Arranque por defecto sin el inspector
- **GIVEN** un clon limpio del repositorio
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** el sistema levanta como antes y no se crea el contenedor `redisinsight`

#### Scenario: Arranque con el perfil
- **GIVEN** el sistema levantado con los valores por defecto
- **WHEN** se ejecuta `docker compose --profile herramientas up -d --wait`
- **THEN** el contenedor `redisinsight` queda `healthy`
- **AND** `http://localhost:5540` muestra la interfaz

#### Scenario: Puerto ocupado
- **GIVEN** una máquina donde el puerto 5540 ya está en uso
- **WHEN** se define `REDISINSIGHT_PORT=5541` en `.env` y se levanta con el perfil `herramientas`
- **THEN** la interfaz queda en `http://localhost:5541`

### Requirement: Conexión al Redis del sistema precargada
Al abrir el inspector, el Redis del compose SHALL aparecer como la conexión `ticketera`, sin configurarla a mano, y SHALL mostrar las claves y los streams que usan los servicios. Volver a levantarlo SHALL dejar una sola conexión `ticketera`.

#### Scenario: Ver los streams de los servicios
- **GIVEN** el sistema levantado con el perfil `herramientas` y un usuario recién registrado en identity
- **WHEN** se abre `http://localhost:5540` y se entra a la conexión `ticketera`
- **THEN** se ve el stream `identity.usuario` con el evento `UsuarioRegistrado` y el grupo de consumidores `notifications`

#### Scenario: Levantarlo dos veces
- **GIVEN** el inspector ya levantado una vez con su volumen
- **WHEN** se ejecuta otra vez `docker compose --profile herramientas up -d --wait`, o se reinicia el contenedor
- **THEN** la lista de conexiones tiene una sola `ticketera`

### Requirement: Inspector accesible solo desde la máquina local
El inspector no pide credenciales y puede modificar o borrar claves. Por eso el compose SHALL publicar su puerto solo en la interfaz local de la máquina (`127.0.0.1`), nunca en todas las interfaces.

#### Scenario: Acceso desde otra máquina de la red
- **GIVEN** el inspector levantado en una máquina de la red local
- **WHEN** otra máquina de la misma red abre `http://<ip-de-la-máquina>:5540`
- **THEN** la conexión es rechazada

#### Scenario: Acceso desde la misma máquina
- **GIVEN** el inspector levantado
- **WHEN** se abre `http://localhost:5540` en la misma máquina
- **THEN** se muestra la interfaz

### Requirement: Licencia aceptada por cada persona
El compose SHALL no aceptar la licencia del inspector en nombre de quien lo usa. La primera vez que se abre con un volumen nuevo, la interfaz SHALL mostrar los términos y SHALL pedir aceptarlos antes de mostrar los datos.

#### Scenario: Primer uso
- **GIVEN** el inspector levantado con un volumen nuevo
- **WHEN** se abre `http://localhost:5540` por primera vez
- **THEN** la interfaz pide aceptar los términos de la licencia antes de mostrar la conexión `ticketera`

#### Scenario: Reset completo
- **GIVEN** el inspector usado y con los términos aceptados
- **WHEN** se ejecuta `docker compose --profile herramientas down -v` y se lo vuelve a levantar
- **THEN** su configuración se borró y vuelve a pedir aceptar los términos

### Requirement: Inspector documentado en el README
La sección "Cómo levantar y verificar" del `README.md` SHALL incluir el inspector en la tabla de puertos, indicando que es opcional, y un paso que muestre cómo levantarlo y qué ver en él.

#### Scenario: Seguir el paso del README
- **GIVEN** una persona que solo tiene Docker y el README
- **WHEN** sigue el paso del inspector tal como está escrito
- **THEN** abre la interfaz y ve la conexión `ticketera` con los streams que el paso menciona
