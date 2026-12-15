# recommendations/cache Specification

## Purpose
Define la reutilizaci?n de candidatos, ventas y resultados de Recommendations y su auditor?a, invalidaci?n y degradaci?n.

## Requirements

### Requirement: Caché compartida de candidatos y agregados
El motor SHALL reutilizar entre solicitudes la pasada de candidatos de catalog y el agregado de
vendidos, con TTL de 60 s por defecto. Cada operación contra Redis SHALL tener un plazo total
(0,5 s, resolución del nombre incluida) y las escrituras y contadores SHALL NOT hacer esperar a
la solicitud. Ante un fallo SHALL seguir con la fuente original, y deshabilitada SHALL no usarla.

#### Scenario: Segunda solicitud dentro del TTL
- **WHEN** dos pedidos seguidos piden candidatos con la misma zona/filtros
- **THEN** el segundo no vuelve a catalog y las estadísticas de candidatos suman un acierto

#### Scenario: Redis caído
- **WHEN** Redis no responde
- **THEN** la respuesta se calcula desde catalog/sales y el error se cuenta en las
  estadísticas del proceso; tras 5 fallos seguidos el corte deja de consultarlo por 10 s y
  después prueba con una sola operación

#### Scenario: Redis colgado no demora la respuesta
- **GIVEN** un Redis que no contesta, ni siquiera a la resolución del nombre
- **WHEN** llegan 10 solicitudes de recomendaciones a la vez
- **THEN** cada una responde en menos de 2 s, sin `INCR` aparte de la lectura

### Requirement: Caché de resultados personalizados con invalidación
Los resultados SHALL cachearse por (identidad, zona efectiva, tipos guardados, contexto,
estrategia, límite) y SHALL invalidarse al guardar preferencias o al registrar una vista
nueva de ese usuario. Una respuesta degradada o parcial SHALL NOT almacenarse como resultado
normal. Usuarios distintos SHALL NOT compartir entradas de resultados.

#### Scenario: Hit personalizado
- **WHEN** el mismo usuario repite la consulta dentro del TTL sin cambios
- **THEN** responde lo cacheado sin recalcular contra catalog ni sales

#### Scenario: Invalidación por vista nueva
- **WHEN** el usuario registra una visualización nueva
- **THEN** sus resultados cacheados se borran y la próxima consulta recalcula

#### Scenario: Degradada no se cachea
- **WHEN** sales no responde y la respuesta lleva `sales_no_disponible`
- **THEN** no queda ninguna entrada de resultados y el pedido siguiente recalcula

### Requirement: Estadísticas de caché
`GET /api/v1/cache/estadisticas` SHALL exponer, con el formato común del ADR-0003, los
contadores de aciertos y fallos por dato y los errores de Redis del proceso, solo para
`admin`/`recommendations:admin` o el rol de servicio `recommendations:stats_reader`.

#### Scenario: Formato y autorización
- **WHEN** consulta el rol `recommendations:stats_reader`
- **THEN** recibe `{servicio, habilitada, errores, datos}` con la tasa de aciertos por dato;
  un cliente común recibe 403 y sin token 401

### Requirement: Fallback temporal de candidatos
Ante una caída de catalog, el motor SHALL servir el último barrido conocido si su antigüedad
no supera el máximo configurado (300 s por defecto), revalidando la ventana de venta contra
la hora actual y avisando `candidatos_de_cache`; vencido ese plazo SHALL responder 503.

#### Scenario: Catalog caído con copia reciente
- **WHEN** catalog no responde y el último barrido tiene menos de 300 s
- **THEN** responde 200 con `avisos` incluyendo `candidatos_de_cache`, sin eventos cuya
  venta ya cerró

#### Scenario: Copia vencida
- **WHEN** catalog no responde y el último barrido supera la antigüedad máxima
- **THEN** responde 503
