# Spec: servicio de notificaciones

Status: ready-for-agent

Etapa II, alcance adicional: no figura en `docs/requerimientos.pdf`. Se había adelantado a la Etapa I
(`etapa1-notifications-service`, ya en `dev`) y el 2026-12-02 se pasó a la Etapa II: el servicio queda como
está y sus integraciones (contacto en identity, envío directo y eventos de sales) son de la Etapa II. Surge de una entrevista con `/grill-me` del
2026-11-22 y lo necesita la spec `.scratch/entradas-de-cortesia/spec.md`.

## Problem Statement

La plataforma no tiene forma de avisarle nada a una persona. Un invitado no se entera de que el
owner le regaló una entrada, quien obtuvo una entrada dando solo su email no recibe el link para
completar su registro, y nadie recibe confirmación de lo que pasó con sus entradas. Si cada
servicio mandara sus propios mails, cada uno tendría que conocer plantillas, canales y emails de
los usuarios, y los secretos de los links de seguridad terminarían dispersos.

## Solution

Un microservicio nuevo, notificaciones, es el único que se comunica con las personas. Escucha los
eventos de dominio que ya publican los demás servicios y decide qué avisar, a quién, con qué texto y
por qué canal, sin que esos servicios sepan que existe. Para los mensajes que llevan un secreto,
como el link de un solo uso para completar el registro, identity se lo pide directamente con una
llamada, de modo que el secreto nunca queda guardado en los eventos. En esta versión el único canal
es el email; en el entorno local los mails llegan a una bandeja simulada que se ve en el navegador.
Cada envío queda registrado, y un mail que falla se reintenta sin trabar al resto.

## User Stories

1. Como invitado, quiero recibir un aviso cuando un owner me regala una entrada, para saber que tengo una invitación.
2. Como invitado sin registro completo, quiero que el aviso de cortesía me lleve a la página donde completo mi registro, para poder ver mi entrada.
3. Como persona con registro pendiente, quiero recibir el link para completar mi registro cuando lo pido, para verificar que el email es mío.
4. Como persona con registro pendiente, quiero que ese link me llegue rápido, para completar el registro en el momento.
5. Como persona que pidió el link, quiero un mensaje claro si no se pudo enviar, para saber que tengo que reintentar.
6. Como usuario, quiero que los avisos lleguen al email que tengo hoy en mi cuenta, para no depender de un email viejo.
7. Como usuario, quiero recibir cada aviso una sola vez, para no llenarme de mails repetidos.
8. Como usuario, quiero que los avisos tengan un texto claro y la marca tiketeAR, para reconocerlos y no confundirlos con spam.
9. Como usuario, quiero que un aviso nunca incluya contraseñas, tokens ni datos de pago, para que mi cuenta no corra riesgo si alguien lee mi correo.
10. Como desarrollador, quiero ver en el entorno local los mails enviados en una bandeja web, para probar los flujos sin mandar mails reales.
11. Como administrador, quiero un registro de cada notificación (qué, a quién, cuándo y con qué resultado), para atender reclamos de "no me llegó".
12. Como administrador, quiero que un envío fallido se reintente solo, para que una caída momentánea del servidor de mail no haga perder avisos.
13. Como administrador, quiero que un envío que falla repetidamente quede marcado como fallido para revisión, para que no se reintente para siempre.
14. Como administrador, quiero que un mail que falla no frene el resto de los avisos, para que un problema puntual no trabe toda la cola.
15. Como administrador, quiero consultar las notificaciones fallidas, para revisarlas y decidir qué hacer.
16. Como administrador, quiero que el servicio siga entregando los avisos pendientes después de reiniciarse, para no perder lo que llegó mientras estaba caído.
17. Como administrador, quiero que el servicio de notificaciones pueda caerse sin afectar ventas, pagos ni catálogo, para que un problema de mails no frene la plataforma.
18. Como servicio de identity, quiero pedir el envío de un link de seguridad con una llamada autenticada, para que el token secreto no quede guardado en los eventos.
19. Como servicio de identity, quiero saber enseguida si el envío fue aceptado o no, para avisarle a la persona que reintente.
20. Como servicio productor de eventos (sales, payments, catalog), quiero publicar mis eventos sin saber quién los consume, para no acoplarme a las notificaciones.
21. Como servicio de notificaciones, quiero obtener el email de un usuario a partir de su `user_id`, para que los eventos no tengan que transportar datos personales.
22. Como equipo, quiero sumar una notificación nueva solo con una regla y una plantilla en notificaciones, para no tocar los servicios que publican los eventos.
23. Como equipo, quiero que solo los servicios autorizados puedan pedir envíos directos, para que nadie use la plataforma para mandar mails arbitrarios.
24. Como equipo, quiero que el servicio corra en su propio contenedor con su schema, igual que los demás, para desplegarlo y reiniciarlo de forma independiente.

## Implementation Decisions

- **Servicio nuevo:** notificaciones, con su contenedor, su schema en PostgreSQL y su usuario de base, como el resto de los microservicios. Interfaz Reflex mínima (por ejemplo, la consulta de envíos y fallidos para el admin) y API bajo `/api/v1`, con `/health` y `/health/ready`. Puertos fijos siguiendo la numeración del proyecto.
- **Dueño de las notificaciones:** decide qué notificar, a quién, con qué plantilla y por qué canal a partir de los eventos de dominio que consume. Los productores no lo conocen y no cambian para sumar una notificación.
- **Consumo de eventos:** grupos de consumidores de Redis Streams, entrega al menos una vez. Registra los `event_id` procesados y descarta los duplicados. Al reiniciar retoma desde lo pendiente del grupo. Eventos iniciales: `sales.cortesia.emitida`; los demás se suman como reglas nuevas.
- **Pedidos sincrónicos:** endpoint solo para tokens de servicio, con un rol propio del servicio de notificaciones (del tipo `notificaciones:enviar`), para mensajes transaccionales con secretos. El primer cliente es identity, con el link de un solo uso para completar el registro (y más adelante recuperar la contraseña). El contenido sensible no se persiste en claro en el registro de envíos ni pasa por los streams. Responde si el envío fue aceptado; si el servicio no responde, identity le avisa a la persona que reintente.
- **Destinatario:** los eventos y los pedidos traen el `user_id`, y notificaciones obtiene el email vigente de identity con un endpoint solo para tokens de servicio (`user_id` → email). Funciona igual para los usuarios provisionales. El email no viaja por los streams.
- **Contrato con identity:** dos endpoints de servicio. En identity, `user_id` → email, que requiere un rol de servicio para notificaciones. En notificaciones, el pedido de envío que llama identity.
- **Canal:** solo email en esta versión, detrás de un puerto de envío. En el compose, un servidor de mail simulado con bandeja web (tipo Mailpit), con el mismo criterio que los gateways simulados de payments: todo levanta con Docker y los mails se ven en el navegador.
- **Plantillas:** en notificaciones, en español y con la marca tiketeAR. Nunca incluyen contraseñas, tokens de acceso ni datos de pago; el único secreto permitido es el link de un solo uso que pide identity, y solo en ese mensaje.
- **Registro de envíos:** cada notificación queda registrada con su origen (evento o pedido), destinatario (`user_id`), plantilla, intentos, estado y fechas. Los envíos fallidos se pueden consultar.
- **Reintentos:** con backoff ante fallas del servidor de mail o de identity. Después de N intentos, el envío queda marcado como fallido para revisión, sin bloquear los demás.
- **Resiliencia:** timeouts y circuit breaker en las llamadas a identity y al servidor de mail, con las librerías que ya usa payments. Si notificaciones se cae, los demás servicios no se ven afectados, porque solo publican eventos; lo pendiente se entrega al volver.
- **Sin preferencias:** no hay baja voluntaria ni preferencias en esta versión, porque todo es transaccional. Se suman cuando haya mensajes promocionales (por ejemplo, de las recomendaciones).

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento externo del servicio en sus bordes: lo que entra (eventos en el stream y pedidos a la API) y lo que sale (mails en el puerto de envío y el registro). No se prueban detalles internos.
- **Seam 1, borde de notificaciones (principal):** tests de integración con PostgreSQL y Redis en contenedores, publicando eventos reales en el stream o llamando al endpoint sincrónico, y verificando los mails capturados por un fake del puerto de envío. identity se reemplaza por un fake HTTP. Cubren: el aviso de cortesía con el enlace a la página de registro; el envío pedido por identity, incluido que el link no queda guardado en claro; evento duplicado o reentregado que produce un solo mail; dos consumidores del grupo con el mismo evento producen un solo mail; reintentos con backoff ante fallas del mail o de identity; marca de fallido después de N intentos sin trabar los siguientes; retomar lo pendiente después de reiniciar; endpoint sincrónico rechazado sin token de servicio o sin el rol; usuario inexistente en identity.
- **Seam 2, API de identity:** el endpoint de servicio `user_id` → email (usuario completo, provisional, inexistente y sin el rol de servicio).
- **Prior art:** el relay del outbox y las tareas periódicas de payments e identity (reintentos con backoff), los tests de integración de payments con la app servida y los gateways simulados por HTTP, los helpers de prueba de `ticketera-auth` para tokens de servicio y el circuit breaker con estado en Redis de payments.

## Out of Scope

- Canales distintos del email: avisos dentro de la app, push y SMS.
- Preferencias de notificación, baja voluntaria y mensajes promocionales.
- Envío de mails reales a internet (solo el servidor simulado del compose).
- Notificaciones de otros eventos que no sean las cortesías y el link de registro. Se suman después como reglas nuevas, por ejemplo la confirmación de compra o de transferencia.
- Reenvío manual de fallidos desde la interfaz (en esta versión solo se consultan).

## Further Notes

- Etapa II. El servicio base ya existe en `dev` por `etapa1-notifications-service`; lo que falta (endpoint de
  contacto y llamada de identity, eventos de sales y nuevas reglas) se propone con changes `etapa2-`.
- Cambia el diseño de la spec de cortesías, que ya está actualizada: identity no manda mails por su cuenta, sino que se los pide a notificaciones.
- La implementación se divide en dos changes: identity (endpoint `user_id` → email y la llamada a notificaciones) y el servicio de notificaciones (incluye el servidor de mail simulado en el compose).
