# Spec: simulador y stress test

Status: ready-for-agent

Etapa II (adelantada el 2026-12-09). El enunciado pedía el informe del stress test en la Etapa III,
pero se presenta en la Etapa II. Surge de una entrevista con `/grill-me` del 2026-11-22. Depende de APIs que todavía no existen: la creación de eventos en catalog y la compra
de entradas en sales.

## Problem Statement

Para saber si tiketeAR aguanta una venta masiva sin vender dos veces la misma entrada, hay que
generar mucha actividad real: usuarios que se registran, owners que publican eventos, clientes que
compran al mismo tiempo y pagos que se aprueban o se rechazan. Hoy eso solo se puede hacer a mano,
de a una operación (por ejemplo, con el simulador de payments), y no hay forma de repetir la misma
carga, medirla ni ver su efecto en el sistema.

## Solution

Un servicio de simulación y stress test genera el proceso completo (usuarios, eventos, ventas y
pagos) usando únicamente las APIs públicas de los microservicios, como lo haría la gente real. Desde
una interfaz web se configura cuántos usuarios simulados actúan, a qué ritmo se suman y por cuánto
tiempo, y con qué peso hace cada uno sus tareas, lo que equivale a "n entidades por lapso de tiempo".
Cada corrida marca sus datos con un identificador propio y se ejecuta en un entorno separado del de
trabajo. Mientras corre, el simulador muestra requests por segundo, latencias y errores; y el
dashboard muestra tanto el estado de la corrida como su efecto en las estadísticas de cada servicio.
Al terminar, se verifica que ninguna entrada se haya vendido dos veces.

## User Stories

1. Como integrante del equipo, quiero configurar desde una interfaz web cuántos usuarios simulados actúan, a qué ritmo se suman y durante cuánto tiempo, para generar la carga que necesito.
2. Como integrante del equipo, quiero ajustar el peso de cada tipo de actividad (registros, publicación de eventos, compras, pagos), para reproducir distintos escenarios de uso.
3. Como integrante del equipo, quiero que los usuarios simulados se registren en identity con emails propios de la corrida, para generar cuentas reales sin mezclarlas con las de otras corridas.
4. Como integrante del equipo, quiero que algunos usuarios simulados actúen como event owners y publiquen eventos con sectores numerados y no numerados, para tener oferta sobre la que vender.
5. Como integrante del equipo, quiero que los clientes simulados compren entradas de los eventos publicados, incluidas compras simultáneas de las mismas butacas, para poner a prueba que nunca se vendan dos veces.
6. Como integrante del equipo, quiero que cada compra se pague por payments y que el pago se resuelva en el gateway simulado, para ejercitar el flujo real de cobro, webhook y ledger.
7. Como integrante del equipo, quiero configurar qué proporción de pagos se aprueba, se rechaza o queda pendiente, para probar también los reintentos y los vencimientos.
8. Como integrante del equipo, quiero ver en tiempo real requests por segundo, latencias y errores por tipo de operación, para encontrar los cuellos de botella.
9. Como integrante del equipo, quiero detener una corrida en cualquier momento, para cortar una carga que está afectando al entorno.
10. Como integrante del equipo, quiero correr el simulador sin interfaz y con parámetros fijos, para repetir exactamente la misma carga y comparar resultados.
11. Como integrante del equipo, quiero escenarios de stress documentados con sus parámetros y sus resultados, para cumplir el entregable del stress test.
12. Como integrante del equipo, quiero correr el mismo escenario sin caché, solo con la caché de catalog y con las cachés de catalog y sales, y comparar los resultados, para medir el efecto de la estrategia de caché.
12. Como integrante del equipo, quiero umbrales de aceptación (latencia, tasa de errores, ninguna entrada vendida dos veces) que una corrida verifique al terminar, para saber si el sistema pasó la prueba.
13. Como integrante del equipo, quiero que cada corrida marque todo lo que crea con su identificador, para distinguir sus datos y sus estadísticas de los de otras corridas.
14. Como integrante del equipo, quiero que el simulador corra contra un entorno separado del de trabajo, para no ensuciar los datos de demo con miles de usuarios y eventos.
15. Como integrante del equipo, quiero resetear ese entorno con un comando, para empezar cada prueba desde cero.
16. Como administrador, quiero ver en el dashboard si hay una corrida activa, cuántos usuarios simula y cuántos errores tiene, para seguirla sin abrir otra herramienta.
17. Como administrador, quiero ver en el dashboard cómo crecen los usuarios, eventos, ventas y dinero mientras corre la simulación, para ver su efecto en el sistema.
18. Como integrante del equipo, quiero que el simulador use solo las APIs públicas y nunca escriba en las bases, para que lo que mide sea el comportamiento real del sistema.
19. Como integrante del equipo, quiero sumar escenarios nuevos a medida que aparezcan APIs (creación de eventos, compra), para que el simulador crezca con el sistema.
20. Como integrante del equipo, quiero que un error de un servicio cuente como falla en las métricas en lugar de cortar la corrida, para medir la tasa de errores bajo carga.
21. Como integrante del equipo, quiero que los secretos y credenciales que usa el simulador se configuren por variables y sean solo de desarrollo, para no exponer cuentas reales.

## Implementation Decisions

- **Motor:** Locust, la herramienta de stress test definida en el proyecto. Un servicio propio con su contenedor, los escenarios en Python versionados en el repo y la interfaz web de Locust para configurar usuarios, tasa de arranque, duración y para ver las métricas. También corre sin interfaz (modo headless) con parámetros fijos para corridas reproducibles.
- **Equivalencia con "n entidades por lapso":** la cantidad de usuarios simulados, la tasa con que se suman y el peso de cada tarea determinan cuántas entidades se crean por unidad de tiempo; los escenarios documentan la relación (por ejemplo, cuántos eventos y compras por minuto produce una configuración).
- **Solo APIs públicas:** el simulador usa las APIs de los servicios con los mismos tokens que usarían las personas o los servicios (login de usuarios, token de servicio donde corresponda); nunca escribe en las bases.
- **Escenarios por fases**, a medida que existan las APIs:
  - usuarios: registro e inicio de sesión en identity, y asignación del rol `event_owner` a una parte de ellos;
  - pagos: intentos de pago en payments y su resolución en el gateway simulado;
  - eventos: publicación de eventos con sectores numerados y no numerados en catalog (requiere su API de creación);
  - compras: reserva y compra de entradas en sales, incluidas compras simultáneas de las mismas butacas o del último cupo de una zona (requiere la API de compra).
- **Pagos simulados:** se resuelven con el pago rápido (`resolver-automatico`) de los gateways simulados de payments; la proporción de aprobados, rechazados y pendientes se configura y se logra con los montos especiales del simulador (terminados en `.13` se rechazan, en `.99` quedan pendientes).
- **Identificador de corrida:** cada corrida genera un id que aparece en todo lo que crea (por ejemplo, emails `sim-<corrida>-<n>@...` y nombres de eventos), para separar datos y estadísticas entre corridas.
- **Entorno separado:** el simulador corre contra un proyecto de compose propio (otro nombre de proyecto, con sus volúmenes), que se resetea con `docker compose down -v`. No se usa contra el entorno de trabajo.
- **Estado para el dashboard:** el simulador publica su estado con el contrato genérico de estadísticas del dashboard (corrida activa, usuarios simulados, requests por segundo, errores). El efecto en el sistema se ve en las estadísticas que ya informa cada servicio. El detalle de rendimiento queda en la interfaz de Locust.
- **Verificación al terminar:** una corrida de stress verifica por las APIs que ninguna butaca o cupo se vendió dos veces y que se cumplen los umbrales configurados de latencia y errores.
- **A definir en la spec o el change** (no se recorrieron en la entrevista): con qué credenciales se crean owners y se asignan roles (una cuenta admin propia del entorno de prueba o un cliente de servicio con un rol específico); qué datos necesita sales para forzar la competencia por las mismas butacas; los escenarios concretos y los valores de los umbrales; si el dashboard corre también en el entorno separado.

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento observable del simulador (qué pide a los servicios, qué métricas produce, qué estado publica), no detalles internos de Locust.
- **Seam 1, escenarios contra fakes HTTP (sin Docker):** cada tarea (registrar usuario, asignar rol, publicar evento, comprar, pagar) contra fakes HTTP de los servicios: llama a los endpoints correctos y en orden, marca los datos con el id de corrida, respeta la proporción configurada de pagos en una muestra grande, y un error de un servicio se registra como falla sin cortar la corrida.
- **Seam 2, corrida corta contra el entorno separado (con Docker):** Locust sin interfaz durante unos segundos contra el sistema real en su propio proyecto de compose; al terminar, se verifica por las APIs que los datos de la corrida existen, que ninguna butaca se vendió dos veces y que se cumplen los umbrales de errores. El mismo mecanismo ejecuta los escenarios documentados del stress test.
- **Seam 3, estado del simulador:** el endpoint de estado responde con el contrato genérico del dashboard a partir de estadísticas de Locust simuladas (corrida activa e inactiva, usuarios, requests por segundo, errores).
- **Prior art:** los fakes HTTP y tokens de prueba de los tests de payments y notifications (`ticketera-auth.testing`), el simulador de payments y la verificación con Docker desde una copia limpia de cada change.

## Out of Scope

- Escribir datos directo en las bases o saltear las APIs.
- Correr la carga contra el entorno de trabajo o de demo.
- Pruebas de rendimiento del frontend (navegador) o de la interfaz Reflex.
- Una interfaz propia de configuración distinta de la de Locust (se puede sumar después como una capa sobre su API).
- Borrar los datos generados por una corrida (no hay APIs para eso; se resetea el entorno).
- Los escenarios de eventos y compras hasta que existan sus APIs en catalog y sales.

## Further Notes

- Entregable "stress test" de `docs/requerimientos.pdf`, que el enunciado ubica en la Etapa III. El simulador y el informe con escenarios y resultados se presentan en la Etapa II.
- **Comparación con y sin caché** ([ADR-0003](../../docs/adr/0003-estrategia-de-cache.md), [`estrategia-de-cache`](../estrategia-de-cache/spec.md)): el mismo escenario se corre tres veces, con los interruptores de caché de catalog y sales (`CATALOG_CACHE_HABILITADA`, `SALES_CACHE_HABILITADA`) en: los dos apagados, solo catalog encendido, y los dos encendidos. Antes y después de cada corrida se lee `GET /api/v1/cache/estadisticas` de cada servicio, y el informe compara latencias, requests por segundo, errores y tasa de aciertos.
- Orden sugerido: la base del servicio con los escenarios de usuarios y pagos, el estado para el dashboard y el entorno separado; después los escenarios de eventos y compras cuando catalog y sales tengan sus APIs.
- Se relaciona con la spec del dashboard (`.scratch/dashboard-de-estado/spec.md`), que define el contrato genérico de estadísticas.

## Comments

- 2026-12-09: pasa a la Etapa II, en dos fases (entrevista `/grill-me` del dataset de eventos).
  - **Fase 1, catálogo y navegación:** la carga de eventos con el cargador de
    `.scratch/dataset-eventos-ar/`, y escenarios de Locust de lectura (landing, búsqueda, detalle) y
    de alta de usuarios.
  - **Fase 2, compras:** compras según las personas del dataset, con competencia por butacas y la
    verificación de que no hay doble venta.

  Los bloqueos abiertos se resuelven en este trabajo, con decisiones propias: el límite de login de
  identity (30 por minuto por IP), la falta de una API de pago en payments y los datos de sales para la
  competencia por butacas. El dataset (`etapa2-platform-dataset-eventos`) va antes y por separado.
  Con eso quedan resueltas dos preguntas de "A definir":
  - **Eventos:** los aporta el dataset, con un `event_owner` por productora que crea el cargador con la
    cuenta admin del entorno.
  - **Compras coherentes:** las aportan las personas del dataset.
- 2026-12-12: no hay Etapa III, así que el informe del stress test se presenta en la Etapa II. Se suma
  la comparación con y sin caché de ADR-0003 (tres corridas con los interruptores de caché y lectura
  de `GET /api/v1/cache/estadisticas`), definida en la entrevista con `/grilling` de
  `.scratch/estrategia-de-cache/`.
- 2026-12-13: vuelve a haber Etapa III, con las entradas de cortesía
  (`.scratch/entradas-de-cortesia/`). El simulador y el informe del stress test siguen en la Etapa II.
- 2026-12-14 (cierre de la Etapa II): la fase 1 y la comparación con y sin caché (tres corridas de lectura con los 1.500 eventos del dataset, resultado en `docs/validacion-cache-etapa2.md`, criterio: cero errores y aciertos mayores que cero, sin umbral de mejora) quedan en la Etapa II. La fase 2 (compras con competencia por butacas y doble venta) y el informe del stress test pasan a la Etapa III.
- 2026-12-15 (cierre de la Etapa II): la comparación con y sin caché cumple el criterio: 0 errores y
  aciertos en las dos cachés ([resultado](../../docs/validacion-cache-etapa2.md)). Para la Etapa III se
  suma encontrar por qué el modo con las dos cachés fue más lento que el de solo catalog.
