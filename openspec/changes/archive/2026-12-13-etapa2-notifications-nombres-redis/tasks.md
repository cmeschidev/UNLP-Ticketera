# Tasks

Todo el change es de `services/notifications`, salvo el paso del `README.md` raíz y la variable del
`docker-compose.yml`.

## 1. Nombres

- [x] 1.1 `infrastructure/cola.py`: `STREAM_COLA` pasa a `notifications:cola` (docstring incluido); los tests usan la constante.
- [x] 1.2 `fake_sms/bandeja.py`: `CLAVE_BANDEJA` y `CLAVE_FALLAS` pasan a `notifications:simulador_de_sms:bandeja` y `:fallas`.

## 2. Streams de la Etapa III

- [x] 2.1 `domain/eventos.py`: `STREAMS_ETAPA_III` con `sales.cortesia` y `streams_con_regla(incluir_etapa_iii=False)`; verificar con el test de la función.
- [x] 2.2 `settings.py`: `consumir_etapa_iii` (`NOTIFICATIONS_CONSUMIR_ETAPA_III`, apagada) y `container.py` la pasa al consumidor; verificar con los tests de settings y del contenedor.
- [x] 2.3 `ConsumidorDeEventos.run` sin streams espera la parada sin tocar Redis; verificar con un test de integración.
- [x] 2.4 Los tests de punta a punta encienden la variable.

## 3. Consumidores viejos

- [x] 3.1 `asegurar_grupos` borra los consumidores ajenos sin pendientes e inactivos desde `reclamo_ms`; verificar con tests de integración (borra el viejo, conserva el que tiene pendientes y el reciente).

## 4. Cierre

- [x] 4.1 README del servicio (aviso, simulador de SMS, cómo agregar una regla de una etapa futura, variable), `README.md` raíz (paso 5 de notifications) y `docker-compose.yml`.
- [x] 4.2 Suite completa de notifications, `ruff check`, `ruff format --check` y `openspec validate etapa2-notifications-nombres-redis --strict`.
