## Diseño

La validación del dominio y la base ya admiten de 1 a 100 asientos por fila. La API y la interfaz
usan ese valor y mantienen el UUID5 compartido con Sales. Los sectores de eventos publicados
conservan su inmutabilidad.

Tras la transición atómica en Catalog, tanto la API como la interfaz notifican a Sales usando
su `PUT /api/v1/events/{evento_id}/inventory`. Un fallo de red, autenticación o respuesta no
revierte la publicación. Sales puede reconciliar desde el listado público con el ciclo existente.

Sales y la configuración de Compose deben estar integrados primero. El outbox y Redis Streams
siguen en el change independiente `etapa2-catalog-contrato-eventos`.
