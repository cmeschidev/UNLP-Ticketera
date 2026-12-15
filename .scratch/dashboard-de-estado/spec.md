# Spec: dashboard de estado y estadísticas

Status: ready-for-agent

Etapa II, alcance adicional (no figura en `docs/requerimientos.pdf`); se pasó de la Etapa I a la II el
2026-12-02. Surge de entrevistas con
`/grill-me` del 2026-11-22 (dashboard central) y del 2026-11-23 (métricas por servicio, mini
dashboards con un rol de administrador por servicio y dashboard del owner). El destino por rol al
iniciar sesión que definía esta spec lo reemplaza `.scratch/navegacion/spec.md` (2026-11-25).

**2026-12-14: alcance partido entre etapas.** Quedan en la Etapa II el contrato compartido, el dashboard
central, las estadísticas de identity y de notifications y el mini dashboard de identity. Pasan a la
Etapa III:
- las estadísticas (endpoint, métricas y mini dashboard) de catalog, sales, payments y recommendations;
- las métricas por owner de sales y payments y el dashboard del owner en catalog, que dependen de esas
  métricas;
- el mini dashboard de notifications.

Mientras tanto el panel central muestra esos servicios con "todavía no publica estadísticas".

## Problem Statement

El administrador no tiene un lugar donde ver si tiketeAR está funcionando ni cómo le va. Para saber
si un servicio está caído, si un gateway de pago tiene el circuito abierto o si el mail funciona, hoy
hay que mirar contenedor por contenedor; y los números básicos del negocio (cuántos usuarios hay por
rol, qué eventos vienen, cuánto se vendió, cuánto dinero tiene cada owner o pasó por cada gateway)
están repartidos en las bases de cada servicio, sin una vista que los junte.

## Solution

Un microservicio nuevo de dashboard muestra en una sola página, solo para administradores, el estado
de todo el sistema y las estadísticas básicas de cada servicio. Cada servicio publica sus propios
números con un formato común, y el dashboard los consulta y los dibuja sin conocer el dominio de cada
uno. La salud de la infraestructura (PostgreSQL, Redis, el mail y los gateways de pago) se arma con lo
que informa cada servicio sobre sus dependencias. La página se refresca sola cada 30 segundos y tiene
un botón para refrescar; si un servicio no responde, se muestra como no disponible y el resto del
panel sigue funcionando.

Las métricas de cada servicio se definen una sola vez con esa interfaz común y alimentan varios
tableros: cada servicio tiene su propio mini dashboard para su administrador (un rol por servicio,
como `sales:admin`, que el `admin` general tiene implícitamente), el event owner tiene en catalog un
dashboard con las métricas de sus eventos (entradas vendidas y dinero), y el dashboard central del
administrador las reúne todas. A los tableros se entra por un link; no son el destino del login.

## User Stories

1. Como administrador, quiero ver en una sola página si cada microservicio está funcionando, para detectar un problema sin revisar contenedor por contenedor.
2. Como administrador, quiero ver si cada servicio llega a su base de datos y a Redis, para saber si una falla es del servicio o de su infraestructura.
3. Como administrador, quiero ver el estado del circuito de cada gateway de pago (cerrado, abierto, semiabierto), para saber si se puede cobrar por cada medio.
4. Como administrador, quiero ver si el envío de mails funciona, para saber si los avisos están llegando.
5. Como administrador, quiero ver cuántos usuarios hay por rol, para conocer el tamaño de la plataforma.
6. Como administrador, quiero ver cuántos eventos vigentes hay, para conocer la oferta actual.
7. Como administrador, quiero ver los próximos 10 eventos con su fecha y su capacidad, para anticipar la demanda.
8. Como administrador, quiero ver cuántas entradas se vendieron hoy y en la semana, según su estado, para seguir las ventas.
9. Como administrador, quiero ver un aviso de "sin datos todavía" en las ventas mientras sales no venda entradas, para no confundir la ausencia de datos con cero ventas.
10. Como administrador, quiero ver la situación de los owners (retenido, disponible y liquidado), para saber cuánto dinero se les debe y cuánto se les pagó.
11. Como administrador, quiero ver el dinero cobrado por cada gateway de pago, para conocer el peso de cada medio.
12. Como administrador, quiero que la página se actualice sola cada 30 segundos, para tenerla abierta como monitor.
13. Como administrador, quiero un botón para refrescar en el momento, para confirmar un cambio sin esperar.
14. Como administrador, quiero ver cuándo se obtuvo cada dato, para saber si lo que veo está al día.
15. Como administrador, quiero que un servicio caído o lento aparezca como "no disponible" sin que el resto del panel deje de mostrarse, para que una falla no me deje sin información.
16. Como administrador, quiero que el panel indique qué servicio no respondió y por qué (timeout, error, formato inválido), para saber dónde mirar.
17. Como event owner o cliente, no quiero acceder al dashboard, porque muestra dinero de todos los owners; la página y su API tienen que rechazarme.
18. Como equipo, quiero que cada servicio sea dueño de sus números y los publique en un formato común, para no acoplar el dashboard a los dominios.
19. Como equipo, quiero sumar un indicador nuevo en un servicio sin tocar el dashboard, para que el panel crezca con el sistema.
20. Como equipo, quiero sumar un servicio nuevo al panel con solo configurar su dirección, para no cambiar código del dashboard.
21. Como equipo, quiero que los endpoints de estadísticas solo los pueda llamar el dashboard con su token de servicio, para que los números internos no queden expuestos.
22. Como equipo, quiero que el dashboard nunca lea las bases de otros servicios, para respetar la regla de una base por servicio.
23. Como equipo, quiero que consultar el panel no sobrecargue a los servicios aunque varios administradores lo tengan abierto, para que el monitoreo no afecte la operación.
24. Como equipo, quiero que el dashboard corra en su propio contenedor y levante con el resto del sistema, para desplegarlo igual que los demás servicios.
25. Como administrador, quiero que el dashboard siga mostrándose cuando identity se cae y la marque como no disponible, para que el monitor no desaparezca justo cuando falla el servicio del que dependen todos.
26. Como administrador de un servicio (por ejemplo, de sales), quiero un mini dashboard en ese servicio con su estado y sus métricas, para seguirlo sin acceso al resto del sistema.
27. Como administrador general, quiero poder entrar a los mini dashboards de todos los servicios sin que me asignen cada rol, para no depender de mantener asignaciones.
28. Como administrador general, quiero asignarle a una persona el rol de administración de un solo servicio, para darle acceso acotado a lo que le toca.
29. Como event owner, quiero un dashboard en catalog con las métricas de cada uno de mis eventos (entradas vendidas por estado, dinero retenido, disponible y liquidado), para saber cómo me va.
30. Como event owner, quiero ver solo mis eventos y mi dinero, nunca los de otros owners, para que mi información sea privada.
31. Como persona con rol de administración o de owner, quiero un link a mi dashboard (en "Servicios" del menú de usuario o en las páginas de mi rol), para ver mis estadísticas cuando las necesito.
32. *(Reemplazada por `.scratch/navegacion/spec.md`: prioridad de roles de la URL de inicio.)*
33. *(Reemplazada por `.scratch/navegacion/spec.md`: vuelta a la página que pidió la sesión.)*
34. Como equipo, quiero que cada servicio calcule sus métricas una sola vez y que su mini dashboard, el endpoint para el dashboard central y las métricas por owner usen ese mismo cálculo, para no duplicar lógica ni mostrar números distintos.

## Implementation Decisions

- **Servicio nuevo `dashboard`:** N = 6, interfaz Reflex en `:3006` y API en `:8006`, con el esqueleto común (contenedor, schema propio aunque casi no guarde datos, `/health`, `/health/ready`, sesión de identity, assets compartidos y bitácora HTTP).
- **Contenedor propio, separado de identity:** aunque el dashboard depende de identity (sesión del admin y token de servicio), no se junta con ella: se mantiene la regla de un contenedor y un despliegue independiente por servicio, un error del dashboard no puede tirar abajo identity, y el monitor no puede caerse junto con lo que monitorea. En el compose, el dashboard declara `depends_on: identity: condition: service_healthy` para el orden de arranque, además de los reintentos que ya tienen el token de servicio y las claves de identity.
- **Comportamiento sin identity:** si identity no responde y no hay claves en caché, la página dice que no se puede validar la sesión, como en los demás servicios. Con la sesión del admin ya validada, el panel sigue mostrándose y marca a identity como no disponible. Los servicios que no se pueden consultar por falta de token de servicio aparecen como "no disponible: sin token de servicio".
- **Origen de los datos:** cada servicio publica su estado y sus estadísticas en un endpoint propio, y el dashboard los consulta por HTTP con su token de servicio. No consume eventos para armar copias y no lee bases ajenas.
- **Contrato genérico:** un modelo compartido en `packages/` (solo el formato, sin lógica de dominio) que todos los servicios devuelven: nombre del servicio, versión, salud, dependencias (nombre, tipo y estado: base, Redis, gateway, SMTP, ...) y una lista de indicadores. Un indicador es un número (clave, etiqueta, valor, unidad, opcionalmente una nota como "sin datos todavía") o una tabla (clave, etiqueta, columnas y filas). Incluye el momento en que se calculó.
- **Métricas definidas una sola vez por servicio:** cada servicio calcula sus indicadores con el contrato genérico en un caso de uso propio, y ese mismo cálculo alimenta su mini dashboard (la página llama al caso de uso, sin llamarse por HTTP a sí misma), el endpoint para el dashboard central y, donde corresponde, las métricas por owner.
- **Endpoint en cada servicio:** una ruta común en todos (por ejemplo `GET /api/v1/estadisticas`). Lo pueden leer el token de servicio del dashboard, con un rol de lectura de estadísticas por servicio (por ejemplo `<servicio>:stats_reader`, con guion bajo porque identity no admite guiones en los roles), y los usuarios con `admin` o `<servicio>:admin`. El dashboard es un cliente de servicio de identity con esos roles. La ruta y el nombre del rol se confirman al proponer los changes.
- **Un rol de administración por servicio:** `identity:admin`, `catalog:admin`, `sales:admin`, `payments:admin` y `notifications:admin`, con la convención `<servicio>:<rol>` que identity ya admite para los usuarios. Los asigna solo el `admin` desde identity (un `identity:admin` no puede asignar ningún `<servicio>:admin`).
- **El admin general los tiene todos sin asignarlos:** cada servicio autoriza su mini dashboard y su endpoint de métricas a quien tenga `admin` o `<servicio>:admin`; así no hace falta asignarle al admin los cinco roles ni actualizarlo cuando se suma un servicio.
- **Mini dashboard en cada servicio:** una página en la interfaz de cada servicio (por ejemplo `/admin`), para `admin` y `<servicio>:admin`, con la salud del servicio, sus dependencias y sus métricas, con el mismo formato visual que el dashboard central.
- **Dashboard del owner en catalog:** una página de catalog para `event_owner` con las métricas de cada uno de sus eventos. Catalog pide a sales las entradas vendidas por evento y por estado, y a payments el dinero retenido, disponible y liquidado por evento, en los dos casos con el token del propio owner; cada servicio filtra por el `sub` del token, así un owner solo ve lo suyo. Sales suma un endpoint de métricas por owner (conoce el owner de cada evento por la sincronización del inventario) y payments amplía lo que ya expone en `GET /api/v1/owners/me/saldo` con el detalle por evento. Si alguno no responde, su parte se muestra como no disponible.
- **Destino al iniciar sesión:** lo define `.scratch/navegacion/spec.md` y no incluye los tableros. Cada tablero se alcanza por un link: el central y los mini dashboards, desde "Servicios" del menú de usuario; el del owner, desde sus páginas en catalog.
- **Indicadores iniciales:**
  - identity: usuarios por rol (`admin`, `event_owner`, `customer`), incluidos los provisionales cuando existan.
  - catalog: cantidad de eventos vigentes y tabla con los próximos 10 eventos (nombre, fecha y capacidad total).
  - sales: entradas vendidas hoy y en los últimos 7 días por estado; hasta que exista la venta, los indicadores llevan la nota "sin datos todavía".
  - payments: tabla de owners con retenido, disponible y liquidado, y tabla de gateways con el dinero cobrado y el estado del circuito.
  - notifications: estado del envío de mails (circuito hacia SMTP) y envíos pendientes y fallidos.
- **Infraestructura:** PostgreSQL y Redis se informan como dependencias de cada servicio (lo que ya verifica su `/health/ready`); los gateways de pago, desde los breakers que informa payments; el SMTP, desde notifications; Mailpit se consulta directamente en su `/readyz`.
- **Lista de servicios configurable:** el dashboard lee de su configuración qué servicios consultar y en qué dirección, así sumar uno no requiere cambiar código.
- **Consultas en paralelo con timeout:** el dashboard consulta todos los servicios a la vez, con un timeout corto por servicio (por ejemplo 3 segundos). Un servicio que no responde, responde con error o devuelve un formato inválido se muestra como no disponible con el motivo, sin afectar a los demás.
- **Caché:** el dashboard guarda la última respuesta de cada servicio por un tiempo corto (del orden del intervalo de refresco), para que varios administradores con la página abierta no multipliquen las consultas. El botón de refrescar fuerza una consulta nueva. El lugar (Redis o memoria) se decide al proponer el change.
- **Acceso:** la página y la API del dashboard central son solo para `admin`.
- **Sin historia:** solo el estado actual; las series en el tiempo quedan para más adelante.
- **Changes:** uno para el contrato compartido y el dashboard central; uno por servicio (identity, catalog, sales, payments, notifications) para sus métricas, su endpoint y su mini dashboard; uno en identity para los roles de administración por servicio; uno en sales y otro en payments para las métricas por owner; y uno en catalog para el dashboard del owner.

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento externo en la API de cada servicio y en el borde del dashboard, nunca detalles internos.
- **Seam 1, borde del dashboard (principal):** la API del panel (`GET /api/v1/panel` o similar, admin) y la página, con cada servicio y Mailpit reemplazados por fakes HTTP en el transporte del cliente, que pueden responder bien, lento, con error o con un formato inválido. Cubren: el panel completo con todos los servicios; un servicio caído, lento o con formato inválido que aparece como no disponible con su motivo sin frenar a los demás; la caché entre refrescos y el refresco forzado; sales con "sin datos todavía"; acceso rechazado para roles distintos de admin; identity caída (con la sesión ya validada, el panel se muestra con identity no disponible; sin token de servicio, los servicios aparecen como "no disponible: sin token de servicio").
- **Seam 2, endpoint de estadísticas de cada servicio:** en la API de cada servicio, con su base real en contenedores (testcontainers): la respuesta cumple el contrato compartido, los números coinciden con datos conocidos cargados en el test, el endpoint acepta el token de servicio del dashboard y a los usuarios `admin` y `<servicio>:admin`, y rechaza al resto (sin token, otro rol de usuario, servicio sin rol).
- **Mini dashboard de cada servicio:** tests del State de la página con el caso de uso de métricas: muestra lo mismo que el endpoint, acepta `admin` y `<servicio>:admin`, rechaza otros roles con "sin permiso" y un administrador de otro servicio no entra.
- **Métricas por owner (sales y payments):** en su API con base real: un owner recibe solo sus eventos y su dinero, otro owner no ve los ajenos, un usuario sin `event_owner` es rechazado.
- **Dashboard del owner en catalog:** tests del State con sales y payments reemplazados por fakes HTTP: arma la tabla por evento, manda el token del owner, muestra como no disponible la parte de un servicio caído.
- **Acceso por link:** el menú muestra cada tablero solo a quien corresponde y solo si existe.
- **Contrato compartido:** tests unitarios del modelo (validación de números y tablas, campos obligatorios, rechazo de formatos inválidos).
- **Prior art:** los tests de integración de payments y notifications (app servida, fakes HTTP de otros servicios, tokens de servicio de prueba con los helpers de `ticketera-auth`) y los tests de salud de cada servicio.

## Out of Scope

- Historia y gráficos en el tiempo (series de ventas, uptime).
- Alertas o avisos automáticos cuando algo cae.
- Acceso de owners o clientes al dashboard central (los owners tienen su propio dashboard en catalog; los clientes no tienen dashboard).
- Consultas directas a PostgreSQL o Redis desde el dashboard (salvo Mailpit, que no pertenece a un servicio).
- Métricas de rendimiento (latencias, tasas de error por endpoint) y la bitácora HTTP en el panel.
- Permisos de escritura asociados a los roles `<servicio>:admin` (por ahora solo dan acceso a ver el mini dashboard y las métricas del servicio). La excepción es `identity:admin`, que asigna roles comunes y decide solicitudes de roles según `.scratch/solicitudes-de-roles/spec.md`.

## Further Notes

- Alcance adicional de la Etapa II (antes Etapa I): los changes tienen que declararlo así y usar el prefijo
  `etapa2-`; lo que pasó a la Etapa III (ver la nota del 2026-12-14 al principio) usa `etapa3-`. Los roles `<servicio>:admin` ya existen desde la Etapa I (`etapa1-identity-solicitudes-roles`), y
  la entrada "Dashboard" del menú sigue apagada (`TICKETERA_MENU_DASHBOARD=false`) hasta que exista.
- Orden sugerido: el contrato compartido primero; después los roles de administración por servicio en identity; luego las métricas, el endpoint y el mini dashboard de cada servicio (sales ya tiene la venta de entradas, así que sus métricas tienen datos reales); después las métricas por owner en sales y payments y el dashboard del owner en catalog; los links a cada tablero cuando exista; y el dashboard central, que puede empezar en paralelo con fakes.
- El dashboard necesita un cliente de servicio propio en identity con los roles de lectura de estadísticas de cada servicio.
- 2026-12-12: la estrategia de caché ([ADR-0003](../../docs/adr/0003-estrategia-de-cache.md)) agrega
  en catalog y sales `GET /api/v1/cache/estadisticas`, con la misma autorización que esta spec
  (`admin`, `<servicio>:admin` o `<servicio>:stats_reader`). Cuando se implemente el endpoint
  general de estadísticas, puede sumar la tasa de aciertos de la caché como indicador y Redis en
  dependencias.
