# Tasks

Todo el change es de `services/notifications`: no cambia identity ni el compose. Los tests de integración usan PostgreSQL y Redis en contenedores (testcontainers).

## 1. Dominio (notifications/domain)

- [x] 1.1 Las reglas devuelven una lista (design D1):
  - `Regla` devuelve `list[AvisoAGenerar | AvisoAAdmins]`, con `AvisoAAdmins(plantilla, parametros, solicitante_id)` nuevo;
  - `aplicar_regla` mantiene `None` para el evento sin regla, `VersionNoSoportada` y `EventoInvalido`;
  - la regla de cortesía devuelve una lista de un elemento.

  Verificar con `tests/unit/test_eventos.py` actualizado: la cortesía sigue igual y una regla con lista vacía no es `None`.
- [x] 1.2 `ROLES_LEGIBLES` y la función que traduce un rol (design D3). Verificar con un test unitario: los cuatro roles conocidos y uno desconocido, que queda tal cual.
- [x] 1.3 Las diez reglas de identity de la tabla de design D3, con `ContextoReglas.catalog_ui_url`. Verificar con tests unitarios por fila:
  - plantilla, destinatario y parámetros;
  - `origen` `sistema` y ausente;
  - `solicitud_id` presente, `null` y ausente;
  - revocación de `customer` y cancelación, que devuelven `[]`;
  - falta de `user_id` o `rol`, que da `EventoInvalido`;
  - versión 2, que da `VersionNoSoportada`.
- [x] 1.4 `STREAMS` pasa a `stream → frozenset(event_types)` y suma `identity.usuario` e `identity.solicitud_rol`. `USOS` suma lo que usan las reglas nuevas. Verificar que `streams_con_regla()` devuelve los dos de identity sin `sales.cortesia`, y que con `incluir_etapa_iii=True` devuelve los tres.
- [x] 1.5 Constantes de las ocho plantillas en `domain/plantillas.py` (design D7), con su contenido en español y el texto de cada `accion` y `estado`, más `PLANTILLAS_DE_ENVIO_DIRECTO` (design D5). Verificar con tests unitarios de renderizado:
  - cada plantilla con sus variables;
  - `rol-actualizado` con las dos acciones;
  - `cuenta-estado` con los dos estados: el link al login solo con `reactivada`;
  - `recuperar-contrasena` con y sin `nombre`.
- [x] 1.6 `DirectorioDeContactos.contactos_admin()` en `domain/puertos.py`, y el fake del directorio en `tests/fakes.py` con admins configurables y fallas transitoria y definitiva. Verificar que los tests existentes que usan el fake siguen pasando.

## 2. Aplicación (notifications/application)

- [x] 2.1 `RegistrarNotificacionDeEvento` (design D1, D2, D4):
  - expande `AvisoAAdmins` antes de la transacción, con los contactos de admins y el de quien pide;
  - registra todos los avisos de un evento en una sola transacción;
  - devuelve los resultados nuevos `SIN_AVISO` y `PLANTILLA_INACTIVA`, y `notificacion_ids`;
  - propaga `FallaTransitoria` y convierte la `FallaDefinitiva` de quien pide en `INVALIDO`.

  Verificar con `tests/unit/test_casos.py`:
  - dos admins dan dos notificaciones;
  - la lista vacía da `SIN_AVISO` y un warning;
  - identity caído propaga la falla sin registrar nada;
  - el 404 de quien pide da `INVALIDO`;
  - el evento repetido da `DUPLICADO` sin filas nuevas;
  - la plantilla inactiva da `PLANTILLA_INACTIVA`;
  - `solicitante_email` se guarda cifrado y no en los parámetros.
- [x] 2.2 El consumidor registra en el log `evento_sin_aviso` y `plantilla_inactiva` en `info`, y deja sin confirmar el mensaje cuando el registro lanza `FallaTransitoria`. Verificar con tests unitarios del consumidor con Redis falso o de integración en `test_consumidor.py`: el mensaje queda pendiente y se procesa al reclamarlo.
- [x] 2.3 `DesactivarPlantilla` y `_verificar_reglas` permiten desactivar las plantillas del sistema que no están en `PLANTILLAS_DE_ENVIO_DIRECTO` (design D5). Verificar con `tests/unit/test_casos_plantillas.py`:
  - `bienvenida` y `cortesia-emitida` se desactivan y se reactivan;
  - `recuperar-contrasena` y `verificacion-email` responden 409;
  - una plantilla inactiva sigue exigiendo las variables de su regla.

## 3. Infraestructura (notifications/infrastructure y alembic)

- [x] 3.1 Migración que cambia `uq_notificacion_evento` a `(event_id, plantilla, user_id)` (design D2), con su modelo y un `downgrade` que la vuelve atrás. Verificar con `test_migrations.py` y `test_repositorios.py`:
  - dos notificaciones del mismo evento y plantilla para dos `user_id` se guardan;
  - la misma terna da `EventoDuplicado`;
  - `test_los_modelos_coinciden_con_las_migraciones` pasa.
- [x] 3.2 Migración que siembra las ocho plantillas (design D7), con el contenido congelado, `ON CONFLICT (nombre) DO NOTHING` y un `downgrade` conservador. Verificar:
  - con `test_migrations.py`:
    - una base nueva queda con doce plantillas del sistema;
    - una base con las cuatro anteriores suma las ocho sin tocar las otras;
    - una `recuperar-contrasena` creada antes por un admin se conserva como no del sistema;
    - el downgrade conserva una plantilla editada;
  - con un test unitario, que el contenido de la migración coincide con las constantes del dominio.
- [x] 3.3 `DirectorioIdentity` pasa a `GET /api/v1/users/{user_id}/contact` y suma `contactos_admin()` con `GET /api/v1/users/contacts?role=admin` (design D6). Verificar con `tests/unit/test_contactos.py`, con transporte de httpx simulado:
  - ruta nueva, 200, 404, 401 con token renovado, 5xx con reintentos y circuito abierto;
  - lista de admins válida, vacía, un cuerpo que no es lista y un elemento sin email.
- [x] 3.4 `catalog_ui_url` en `settings.py`, que se lee de `TICKETERA_CATALOG_UI_URL` con el valor por defecto `http://localhost:3002`, y se pasa a `ContextoReglas` en `container.py` (design D8). Verificar con `tests/unit/test_settings.py`: el valor por defecto, uno propio y una URL inválida, que da `SettingsError`.
- [x] 3.5 Test de integración con Redis y PostgreSQL reales en `test_consumidor.py` o `test_punta_a_punta.py`, con identity simulado:
  - un `UsuarioRegistrado` con `origen=registro` en `identity.usuario` termina en un mail `bienvenida` entregado al email del contacto;
  - un `SolicitudRolCreada` en `identity.solicitud_rol` deja dos notificaciones para dos admins;
  - el grupo se crea desde `$` y no avisa por un evento publicado antes.
- [x] 3.6 Editor de plantillas (`/plantillas/{nombre}`): el botón "Desactivar" se habilita según `se_puede_desactivar` y no por `sistema`; test en `test_pagina_plantillas.py` de que `bienvenida` se desactiva y `completar-registro` no.

## 4. Documentación

- [x] 4.1 README de notifications:
  - reglas de identity y nombres legibles de los roles;
  - las ocho plantillas con sus variables;
  - qué plantillas del sistema se pueden desactivar;
  - las rutas nuevas de contacto;
  - el orden de despliegue respecto de identity.

  Verificar que los nombres coinciden con el dominio y la migración.
- [x] 4.2 Un paso nuevo al final de "Cómo levantar y verificar" del README raíz para los avisos de identity, sin pasos a mano: bienvenida al registrarse, aviso al admin por una solicitud de organizador, un solo mail al aprobarla y la recuperación de contraseña con su aviso de cambio. Verificar siguiéndolo en el paso 5.2.

## 5. Verificación local (antes de cualquier commit)

- [x] 5.1 Correr `uv run pytest` en `services/notifications` (unitarios e integración), `uv run ruff check`, `uv run ruff format --check` y `openspec validate etapa2-notifications-avisos-identity --strict`; todo en verde.
- [x] 5.2 Verificar con Docker solamente, desde un worktree temporal que mergea esta rama con el identity del PR #232, con `docker compose -p <proyecto> up --build --wait` y volúmenes nuevos, sin tocar los `ticketera_*` (design D10):
  - notifications arranca y `/plantillas` lista las doce del sistema;
  - registrarse por la página de identity hace llegar la bienvenida a Mailpit, con el link a `/events`;
  - los usuarios demo no reciben bienvenida;
  - "¿Olvidaste tu contraseña?" manda el link, el link permite restablecerla y llega el aviso de contraseña restablecida;
  - pedir ser organizador desde catalog avisa a cada admin, y al aprobarlo llega un solo mail;
  - desactivar `bienvenida` en `/plantillas` corta la bienvenida del siguiente registro.

  Al terminar, `docker compose -p <proyecto> down -v` y borrar el worktree.
- [x] 5.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear.

## Workflow follow-up

- Con la confirmación del usuario:
  - commitear en `feature/notifications/etapa2-notifications-avisos-identity`;
  - archivar el change con su entrada en `docs/bitacora.md`;
  - abrir el PR a `service/notifications`.
- Integrar `service/identity` (con #232) en `dev` antes que `service/notifications` (design, Risks).
- Al tener las dos ramas en `dev`:
  - sacar del paso 22 del README raíz la creación manual de `recuperar-contrasena`;
  - unir los pasos de identity y de notificaciones;
  - si la plantilla se creó a mano en un entorno local, borrarla o editarla.
- Marcar `.scratch/notificaciones-identity/spec.md` como hecha cuando los dos changes estén archivados.
