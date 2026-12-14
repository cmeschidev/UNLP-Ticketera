## MODIFIED Requirements

### Requirement: Límite de intentos de login
Identity SHALL limitar los intentos de login por IP y los intentos fallidos por email. Al
superar el límite SHALL responder 429 con `Retry-After`, sin verificar la contraseña. El límite
MUST NOT bloquear la cuenta: vence solo, y no impide renovar sesiones ya abiertas. Los valores
por defecto son 30 intentos por IP por minuto y 5 fallos por email en 15 minutos, y SHALL poder
cambiarse por configuración, nunca apagarse.

#### Scenario: Demasiados fallos para un email
- **GIVEN** 5 logins fallidos para `ana@example.com` en los últimos 15 minutos
- **WHEN** se intenta otro login para ese email, aun con la contraseña correcta
- **THEN** se responde 429 con `Retry-After`

#### Scenario: Demasiados intentos desde una IP
- **GIVEN** 30 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento desde esa IP
- **THEN** se responde 429 con `Retry-After`

#### Scenario: El límite vence
- **GIVEN** un email limitado por intentos fallidos
- **WHEN** pasa la ventana de 15 minutos
- **THEN** el login con la contraseña correcta responde 200

#### Scenario: Redis no disponible
- **GIVEN** Redis no responde
- **WHEN** se inicia sesión con credenciales correctas
- **THEN** se responde 200 y se registra una advertencia de que el límite no se aplicó

#### Scenario: Límite por IP configurado más alto
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=1000`
- **AND** 500 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento con credenciales correctas desde esa IP
- **THEN** se responde 200

#### Scenario: Límite por IP configurado más bajo
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=3` y `LOGIN_VENTANA_IP_SEGUNDOS=60`
- **AND** 3 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento desde esa IP
- **THEN** se responde 429 con un `Retry-After` de 60 segundos o menos

#### Scenario: Fallos por email configurados
- **GIVEN** identity arrancado con `LOGIN_FALLOS_POR_EMAIL=2` y `LOGIN_VENTANA_EMAIL_SEGUNDOS=300`
- **AND** 2 logins fallidos para `ana@example.com`
- **WHEN** se intenta otro login para ese email, aun con la contraseña correcta
- **THEN** se responde 429 con un `Retry-After` de 300 segundos o menos

#### Scenario: Muchos logins simultáneos desde una IP
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=100`
- **WHEN** llegan 150 intentos de login al mismo tiempo desde una IP
- **THEN** exactamente 100 se procesan y los otros 50 responden 429

## ADDED Requirements

### Requirement: Configuración del límite de login validada
Identity SHALL leer `LOGIN_INTENTOS_POR_IP`, `LOGIN_VENTANA_IP_SEGUNDOS`, `LOGIN_FALLOS_POR_EMAIL` y `LOGIN_VENTANA_EMAIL_SEGUNDOS`; sin definir valen 30, 60, 5 y 900. Un valor que no sea un entero positivo SHALL impedir el arranque, con un error que nombra la variable.

#### Scenario: Sin variables
- **GIVEN** ninguna de las cuatro variables definida
- **WHEN** arranca identity
- **THEN** el límite es de 30 intentos por IP por minuto y 5 fallos por email en 15 minutos

#### Scenario: Valor cero para apagarlo
- **GIVEN** `LOGIN_INTENTOS_POR_IP=0`
- **WHEN** arranca identity
- **THEN** no arranca y el error menciona `LOGIN_INTENTOS_POR_IP` y que debe ser un entero positivo

#### Scenario: Valor no numérico
- **GIVEN** `LOGIN_VENTANA_EMAIL_SEGUNDOS=quince`
- **WHEN** arranca identity
- **THEN** no arranca y el error menciona `LOGIN_VENTANA_EMAIL_SEGUNDOS`
