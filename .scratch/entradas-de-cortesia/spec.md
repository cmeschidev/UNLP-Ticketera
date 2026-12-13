# Spec: entradas de cortesía, obtención ágil de entradas y transferencia

Status: ready-for-agent

Etapa III (movida desde la Etapa II el 2026-12-13). Alcance adicional: no figura en
`docs/requerimientos.pdf`. Surge de una entrevista con `/grill-me` del 2026-11-22.

## Problem Statement

Un event owner necesita entregar entradas sin cargo a empleados, amigos, periodistas y otros
invitados. Hoy la única forma de obtener una entrada es comprarla con una cuenta registrada, así
que el owner no tiene manera de invitar a nadie, el invitado no puede recibir una entrada si no
tiene cuenta, y nadie puede pasarle su entrada a otra persona. Además, exigir el registro completo
antes de obtener cualquier entrada, paga o gratuita, frena la venta.

## Solution

El owner define, en el diseño de su evento, cuántas entradas de cortesía puede emitir, y desde la
misma interfaz donde administra el evento las emite a personas concretas indicando su email,
nombre y categoría (empleado, amigo, prensa, ...). Cada cortesía es una entrada como cualquier
otra, con precio 0, que ocupa una butaca o un lugar de zona real del evento, así que nunca se
regala algo ya vendido.

Cualquier persona puede obtener una entrada (comprada, gratuita o de cortesía) dando solo su email:
si no tiene cuenta, la plataforma le crea una provisional, con el registro pendiente, y la entrada
vale para entrar al evento aunque nunca complete el registro. Para ver y gestionar sus entradas,
completa el registro verificando que el email es suyo.

El titular de cualquier entrada puede transferirla a otra persona por email hasta el inicio del
evento. En la puerta, el control de ingreso valida la entrada y rechaza las invalidadas por una
transferencia o marcadas como de ingreso no admitido.

## User Stories

1. Como event owner, quiero definir cuántas cortesías puede tener mi evento, para controlar cuánto de su capacidad regalo.
2. Como event owner, quiero poder fijar un cupo de cortesías de hasta toda la capacidad del evento, para hacer eventos solo con invitación.
3. Como event owner, quiero bajar o anular el cupo de cortesías, para vender la capacidad que no voy a regalar.
4. Como event owner, quiero que bajar el cupo nunca afecte a las cortesías ya emitidas, para que mis invitados conserven sus entradas.
5. Como event owner, quiero que la plataforma no me deje fijar un cupo menor que las cortesías ya emitidas, para que los números siempre cierren.
6. Como event owner, quiero emitir una cortesía indicando el email, el nombre y la categoría del invitado, para invitar a empleados, amigos y prensa.
7. Como event owner, quiero elegir las butacas exactas de las cortesías en los sectores numerados, para ubicar a la prensa o a los invitados donde quiero.
8. Como event owner, quiero indicar cuántos lugares de cortesía doy en las zonas no numeradas, para invitar grupos a una zona.
9. Como event owner, quiero que la emisión falle si la butaca o el lugar de zona ya no está disponible, para que una butaca nunca quede vendida y regalada a la vez.
10. Como event owner, quiero que la emisión falle cuando el cupo de cortesías está agotado, para no superar nunca lo que definí.
11. Como event owner, quiero que un pedido de emisión repetido (doble clic o reintento) genere una sola cortesía, para no regalar entradas de más por error.
12. Como event owner, quiero invitar a personas que todavía no tienen cuenta, para poder invitar a cualquiera por su email.
13. Como event owner, quiero ver la lista de mis invitados con su categoría, su entrada y su estado, para saber a quién invité y si la entrada se transfirió.
14. Como event owner, quiero administrar las cortesías desde la misma interfaz donde diseño mi evento, para no necesitar otra herramienta.
15. Como event owner, quiero marcar una cortesía para que no se admita el ingreso de esa persona, para resolver un error o un problema sin anular entradas.
16. Como event owner, quiero que las cortesías de mi evento las emitamos solo yo o un administrador, para que nadie más regale mi capacidad.
17. Como administrador, quiero emitir y gestionar cortesías de cualquier evento, para dar soporte a los owners y corregir problemas.
18. Como invitado, quiero que mi cortesía valga en la puerta aunque nunca complete el registro, para que la invitación simplemente funcione.
19. Como invitado, quiero completar mi registro con el mismo email que usó el owner, para ver y gestionar mis entradas.
20. Como invitado, quiero probar que el email es mío antes de acceder a la cuenta, para que nadie se quede con mis entradas escribiendo mi email.
21. Como invitado, quiero volver a pedir el link de registro cuando vence, para completar el registro cuando quiera.
22. Como cliente sin cuenta, quiero comprar una entrada dando solo mi email, para que comprar sea rápido.
23. Como cliente sin cuenta, quiero obtener una entrada gratuita dando solo mi email, para que ir a un evento gratuito sea fácil.
24. Como cliente, quiero ver mi entrada en la pantalla de resultado apenas la obtengo, para tenerla aunque todavía no haya completado el registro.
25. Como cliente con el registro pendiente, quiero que registrarme normalmente con mi email complete mi cuenta existente, para no perder mis entradas en una cuenta duplicada.
26. Como titular de una entrada, quiero transferir cualquiera de mis entradas (paga, gratuita o de cortesía) a otra persona por email, para que alguien vaya en mi lugar.
27. Como titular de una entrada, quiero poder transferirla hasta que empiece el evento, para ajustar mis planes hasta último momento.
28. Como destinatario de una transferencia sin cuenta, quiero recibir la entrada solo con mi email, para no tener que registrarme antes.
29. Como titular de una entrada, quiero que mi entrada anterior deje de valer al transferirla, para que una misma butaca nunca tenga dos entradas válidas.
30. Como controlador de ingreso, quiero validar una entrada y obtener una respuesta clara de admitir o rechazar, para que solo entren entradas válidas.
31. Como controlador de ingreso, quiero que se rechacen las entradas invalidadas por una transferencia, para que el titular anterior no entre después de transferirla.
32. Como controlador de ingreso, quiero que se rechacen con ese motivo las entradas marcadas como de ingreso no admitido, para saber por qué detener a la persona.
33. Como controlador de ingreso, quiero que una entrada ya validada se rechace si se presenta de nuevo, para que no se use dos veces.
34. Como administrador, quiero que las cortesías queden fuera del historial de compra que usa el sistema de recomendación, para que las invitaciones no distorsionen las recomendaciones.
35. Como administrador, quiero que la plataforma limite cada cuánto se manda un link de registro a un email, para que tiketeAR no se use para mandarle spam a terceros.
36. Como administrador, quiero limitar cuántas altas como invitado llegan desde una misma IP, para que nadie cree cuentas provisionales en masa.
37. Como administrador, quiero que las cortesías y las entradas gratuitas nunca generen intentos de pago, comisiones ni asientos en el ledger, para que las cuentas solo reflejen ventas reales.
38. Como servicio de notificaciones, quiero un evento de dominio cada vez que se emite una cortesía, para avisarle al invitado sin cambiar sales.
39. Como event owner, quiero que la administración de cortesías funcione solo mientras catalog responde y me dé un error claro si no, para que nunca me muestre un cupo o una titularidad incorrectos.

## Implementation Decisions

- **Servicios afectados:** sales (dueño de cortesías, entradas, transferencia y control de ingreso), identity (usuarios provisionales y verificación de email) y catalog (cupo en el diseño del evento y UI de cortesías). payments no cambia: ni las cortesías ni las entradas gratuitas generan intentos de pago, comisión ni asientos en el ledger.
- **Cortesía = entrada común:** sales la modela como una entrada más, con precio 0 y origen "cortesía", sobre el mismo inventario de butacas y cupos de zona y con las mismas garantías contra la doble asignación (restricciones de unicidad en la base y el control de concurrencia de la venta).
- **Entrada gratuita ≠ cortesía:** una entrada gratuita es la de un sector con precio 0 en catalog, que cualquier cliente obtiene con el flujo normal de sales, sin pasar por payments. La cortesía la asigna el owner a personas concretas y descuenta de su cupo.
- **Cupo de cortesías:** dato del diseño del evento en catalog, por evento, que fija el owner sin techo de plataforma (puede llegar al 100% de la capacidad). Es un límite, no una reserva de inventario: las cortesías ocupan butacas recién al emitirse. El owner puede bajarlo o anularlo, pero no por debajo de las cortesías ya emitidas; catalog consulta a sales cuántas hay emitidas antes de aceptar el cambio. Hay que ampliar el contrato `catalog/event-contract` (endpoint del evento y eventos `catalog.evento`) con el cupo.
- **Consulta sincrónica a catalog:** al emitir, sales consulta siempre a catalog el owner del evento y el cupo vigente; no mantiene una copia local. Si catalog no responde, la administración de cortesías devuelve error y el owner no puede operar (aceptado: no es crítico para este requerimiento).
- **Autorización:** emiten y gestionan cortesías solo el owner del evento (según catalog) o un admin. La UI de cortesías vive en catalog, y su backend llama a la API de sales con el token del usuario (no con un token de servicio), para que sales autorice y registre a la persona.
- **Emisión:** atómica, en una sola transacción (verificar cupo, ocupar butaca o lugar de zona y crear la entrada), sin la reserva temporal de la compra porque no hay pago, y con `Idempotency-Key`. En sectores numerados el owner elige las butacas; en zonas, la cantidad.
- **Invitación:** sales guarda los datos de cada invitado (email, nombre, categoría, entrada emitida, quién la emitió y el `user_id` que devuelve identity) y los administra. El email es un dato de la invitación, no una copia de la cuenta.
- **Sin revocación:** una entrada emitida no se revoca. Sobre cualquier entrada se puede registrar la marca "ingreso no admitido", que el control de ingreso aplica.
- **Usuario provisional (identity):** endpoint solo para tokens de servicio que, dado un email, devuelve el `user_id` existente o crea un usuario provisional ("registro pendiente", rol `customer`). Lo usa sales para toda forma de obtener una entrada (compra, gratuita, cortesía, transferencia). El provisional no puede iniciar sesión, sus entradas valen para entrar y no vence. Requiere un rol de servicio nuevo para sales (del tipo `identity:lookup`).
- **Completar el registro (identity):** exige verificar el email con un link de un solo uso que vence (por ejemplo, a las 24 h) y se puede volver a pedir. El registro normal con un email provisional completa esa cuenta en vez de rechazarlo. identity no manda mails por su cuenta: le pide el envío del link al servicio de notificaciones con una llamada sincrónica y token de servicio, para que el token secreto no pase por los streams (spec `.scratch/servicio-de-notificaciones/spec.md`). Si notificaciones no responde, identity le avisa a la persona que reintente en unos minutos. El link se manda solo cuando la persona lo pide.
- **Transferencia:** capacidad de toda entrada, no solo de las cortesías. La hace el titular hacia un email (resuelto o creado como provisional), hasta el inicio del evento. La entrada anterior queda invalidada y se emite una nueva para el destinatario, con la misma butaca o lugar de zona, en la misma transacción.
- **Control de ingreso (sales):** valida una entrada en la puerta y responde admitir o rechazar con el motivo (inválida por transferencia, ingreso no admitido, ya usada, de otro evento). Un ingreso se registra una sola vez; dos validaciones simultáneas de la misma entrada admiten una sola.
- **Eventos de dominio de sales:** `sales.cortesia.emitida` (para el servicio de notificaciones) y el `origen` de cada entrada en los eventos de venta, para que el sistema de recomendación excluya las cortesías del historial de compra. Outbox transaccional, como el resto de los servicios.
- **Abuso:** identity limita los envíos de links por email (por ejemplo, uno cada 10 minutos) y por cliente de servicio; sales limita las altas como invitado por IP. Mismo patrón que los rate limits actuales de login y `/oauth/token`.
- **Servicio de notificaciones:** consume `sales.cortesia.emitida` y le avisa al invitado que tiene entradas, con el enlace a la página donde completa el registro, donde pide el link con token. El aviso proactivo no lleva secretos. Su diseño está en `.scratch/servicio-de-notificaciones/spec.md`; si todavía no existe cuando se implementan las cortesías, las cortesías funcionan igual sin aviso automático y el owner avisa a sus invitados por su cuenta.

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento externo por la API HTTP de cada servicio (pedidos y respuestas, eventos publicados), nunca detalles internos. Un test no tiene que romperse por un refactor que no cambia el comportamiento.
- **Seam 1, API de sales (principal):** tests de integración con PostgreSQL y Redis en contenedores y la app servida de verdad. identity y catalog se reemplazan por fakes HTTP en el transporte del cliente. Cubren: emisión con cupo, owner y butacas; rechazo por cupo agotado, butaca ocupada o usuario no autorizado; idempotencia (misma clave, mismo resultado; otra carga, 409/422); emisiones concurrentes sobre la misma butaca y sobre el último lugar del cupo (una sola gana); obtención como invitado; transferencia (invalidación y reemisión, límite de inicio del evento, transferencias concurrentes de la misma entrada); control de ingreso (motivos de rechazo y doble validación simultánea); eventos publicados por el outbox; catalog caído devuelve error claro.
- **Seam 2, API de identity:** el endpoint de servicio (existente, provisional nuevo, provisional ya existente, sin rol de servicio, pedidos duplicados o concurrentes con el mismo email crean un solo usuario), completar el registro con el link (válido, vencido, ya usado, pedido de nuevo), registro normal sobre una cuenta provisional y rate limits. La llamada a notificaciones se reemplaza por un fake HTTP que captura los pedidos, incluido el caso de notificaciones caído.
- **Seam 3, API de catalog:** el contrato con el cupo (endpoint y eventos), el cambio de cupo (incluido el rechazo por debajo de lo emitido, con sales simulado) y la UI de cortesías contra un fake de la API de sales.
- **Prior art:** los tests de integración de payments (app servida en un hilo, gateways simulados por HTTP, tokens de servicio de prueba), los helpers de prueba de `ticketera-auth` (emisión de tokens de usuario y de servicio, endpoint de tokens simulado) y los tests de concurrencia e idempotencia de payments e identity.

## Out of Scope

- El servicio de notificaciones: tiene su propia spec (`.scratch/servicio-de-notificaciones/spec.md`) y su propio change.
- La reventa de entradas y cualquier transferencia con dinero de por medio.
- Cobrarle al owner un cargo por cortesía.
- La asignación automática de butacas para cortesías.
- La revocación de entradas emitidas (solo existe la marca de ingreso no admitido).
- Devoluciones de entradas transferidas (Etapa III, con las devoluciones).
- La app o el dispositivo del control de ingreso: la spec cubre la validación en sales, no el hardware ni la interfaz de la puerta.

## Further Notes

- Este alcance no figura en `docs/requerimientos.pdf`; los changes de OpenSpec que lo implementen tienen que declararlo como alcance adicional de la Etapa III.
- La implementación se divide en un change por servicio (identity, catalog, sales), en ese orden: identity primero porque sales depende del usuario provisional, y el contrato de catalog antes de que sales lo consuma.
- Las decisiones salen de una entrevista con `/grill-me` del 2026-11-22, que recorrió el árbol de decisiones hasta no dejar preguntas abiertas.

## Comments

- 2026-12-13: pasa de la Etapa II a la Etapa III.
