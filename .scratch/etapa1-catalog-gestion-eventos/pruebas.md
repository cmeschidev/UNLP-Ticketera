# Pruebas — `etapa1-catalog-gestion-eventos`

- **Change:** [`etapa1-catalog-gestion-eventos`](../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
- **Rama:** `feature/catalog/etapa1-catalog-gestion-eventos-ui`
- **Base:** `8d37629` más los cambios locales sin commitear
- **Cierre documental:** 2026-12-01
- **Estado:** evidencia parcial. No hay aprobación final ni archivado.

Este documento reúne la matriz de pruebas y la evidencia. La decisión y sus alternativas están en el [ADR-0001](../../docs/adr/0001-preservacion-formulario-renovacion-sesion.md); los hechos del incidente, en [`issues/04`](issues/04-preservacion-borrador-sesion.md).

## 1. Alcance y método

Se combinan tres fuentes:

1. **Pruebas automatizadas** ejecutadas el 2026-11-30: 98 casos de páginas y 425 casos de la suite unitaria de `catalog`. No se reejecutaron en este cierre.
2. **Pruebas de integración** existentes en el change. Tampoco se reejecutaron en este cierre.
3. **Pruebas manuales de navegador** del 2026-11-30 (TTL 30) y del 2026-12-01 (TTL 900), complementadas con una auditoría de solo lectura de PostgreSQL y logs.

No se ejecutó un clon limpio ni el recorrido completo de `CONTRIBUTE.md`. No se modificaron datos, contenedores, configuración ni ramas para producir este documento.

## 2. Niveles de prueba y qué garantiza cada uno

| Nivel | Qué ejecuta | Qué puede garantizar | Qué no puede garantizar |
|---|---|---|---|
| Unitario de páginas | Handlers y render sobre `SimpleNamespace`, repositorio en memoria, `StaticKeyProvider`, `issue_token`, `ReflexURL`/cookie y reloj falso | Lógica de captura, descarte, restauración, autorización y render de componentes | Reflex runtime, DOM real, WebSocket, cookies reales, HTTP, PostgreSQL ni Identity |
| Unitario de dominio/aplicación/API | Reglas de dominio, casos de uso, esquemas y matriz de acceso con dobles | Validaciones, propiedad, estados, errores y contrato | Persistencia real, concurrencia real ni interfaz |
| Integración | `TestClient`/ASGI, motor SQL real con limpieza de filas y tokens firmados de prueba | Comportamiento de API, SQL, transacciones, 404/409, privacidad y atomicidad | Navegador, Reflex runtime, Identity real, Docker ni concurrencia de usuarios reales |
| Navegador manual | Aplicación completa en Docker | Recorrido visible, notificaciones, modal, redirección y apariencia | Trazabilidad de escrituras intermedias; repetición automática |

## 3. Matriz automatizada

### 3.1 Unitario de páginas — `services/catalog/tests/unit/test_pages_owner_events.py`

**Borrador, sesión y TTL**

| Escenario | Tests exactos | Garantía | Límite |
|---|---|---|---|
| Submit con sesión vencida | `test_envio_con_sesion_vencida_conserva_los_siete_campos_sin_escribir` | Redirige a renovar; el repositorio no recibe altas; el borrador queda ligado y con los siete campos | Cookie y reloj falsos; no prueba el refresh HTTP real |
| Recuperación tras renovar | `test_recupera_el_alta_tras_renovar_y_muestra_el_aviso_ambar`, `test_la_recuperacion_no_depende_del_indicador_auth_refreshed` | Restaura los siete campos, muestra el aviso ámbar y limpia el borrador; no depende de `auth_refreshed` | No prueba la persistencia real de `auth_refreshed` |
| Autofill solo en `form_data` | `test_recupera_valores_de_autofill_que_solo_llegaron_en_form_data` | Recupera valores que el estado nunca reflejó | Simula autofill; no usa navegador real |
| Borrador de otro usuario | `test_borrador_de_otro_usuario_se_descarta_sin_restaurarse` | Descarta sin restaurar ni reetiquetar | No cubre rotores de sesión entre pestañas |
| Borrador de otra operación | `test_borrador_de_otra_operacion_se_descarta_y_no_pisa_el_evento` | Descarta y conserva los datos de la operación actual | Sin base real |
| Borrador vencido | `test_borrador_vencido_se_descarta` | A los 3601 s descarta, vacía y no muestra aviso | Reloj falso; no espera 3600 s reales |
| Edición sobre evento publicado | `test_no_restaura_edicion_sobre_un_evento_publicado` | Descarta el borrador y deja la vista publicada | No verifica aquí el render visual completo |
| Descarte explícito | `test_descartar_borrador_limpia_aviso_y_campos_y_no_reaparece` | Limpia borrador, aviso y campos; no reaparece | Handler directo; no clic real |
| Éxito de alta y publicación | `test_alta_exitosa_descarta_el_borrador_y_el_aviso`, `test_publicacion_exitosa_descarta_el_borrador` | Descarta borrador y aviso; el alta redirige a Mis eventos | Sin persistencia real |
| Admin autorizado | `test_admin_autorizado_recupera_su_edicion_y_conserva_el_owner` | Recupera la edición y conserva `owner_id` | Sin HTTP ni base |
| No hidratación | `test_el_borrador_y_su_vinculo_no_se_hidratan_al_cliente` | Los tres campos backend-only no están en `base_vars` | No inspecciona el tráfico real del WebSocket |
| Aviso ámbar renderizado | `test_formulario_muestra_el_aviso_ambar_de_recuperacion` | El render contiene aviso, color ámbar y botón «Descartar» | No evalúa contraste ni foco reales |
| Permiso denegado o sesión cambiada | `test_alta_sin_permiso_no_guarda`, `test_alta_sin_permiso_descarta_el_borrador_capturado`, `test_edicion_sin_permiso_descarta_el_borrador_capturado` | No escribe y descarta el borrador ligado al usuario anterior | No cubre pestañas reales |
| Doble submit | `test_alta_no_se_duplica_mientras_guarda`, `test_doble_submit_concurrente_no_lo_impide_el_flag_guardando` | El reenvío secuencial se bloquea; el concurrente puede ejecutar el caso de uso dos veces | **No hay idempotencia**; el segundo test documenta la limitación, no la resuelve |

**Alta, edición, detalle y listado**

| Escenario | Tests exactos | Garantía | Límite |
|---|---|---|---|
| Acceso al alta | `test_formulario_nuevo_solo_para_owner`, `test_formulario_nuevo_rechaza_admin_sin_event_owner` | Solo `event_owner` ve el formulario; admin sin rol no | Roles simulados |
| Alta | `test_alta_crea_borrador_del_owner_y_vuelve_a_mis_eventos`, `test_on_submit_renderizado_crea_borrador_del_owner` | Crea con el UUID del principal y vuelve a Mis eventos | Sin base real |
| Edición conserva propietario | `test_guardar_edita_borrador_sin_cambiar_owner`, `test_on_submit_renderizado_guarda_edicion_sin_cambiar_owner`, `test_admin_ve_evento_ajeno_y_conserva_el_owner` | Edita sin cambiar `owner_id`; admin por id también lo conserva | Sin HTTP ni SQL |
| Edición de publicado | `test_guardar_rechaza_evento_publicado` | Rechaza y no escribe | Sin base real |
| Detalle y permisos | `test_owner_carga_su_evento`, `test_owner_no_ve_evento_ajeno`, `test_detalle_rechaza_sin_permiso_del_caso_de_uso`, `test_detalle_con_customer_muestra_sin_permiso`, `test_detalle_sin_sesion_redirige` | Owner propio sí; ajeno y customer no; sin sesión redirige | Dobles de sesión |
| Admin sin `event_owner` | `test_admin_sin_event_owner_no_redirige_y_ve_la_confirmacion` | Llega al detalle y ve la confirmación; no se lo manda a Mis eventos | Sin base |
| Detalle publicado | `test_detalle_publicado_es_solo_lectura_y_no_muestra_el_owner` | Etiqueta «Publicado», sin `owner_id` y sin inputs de edición | Render, no interacción |
| Listado propio | `test_owner_ve_borradores_y_publicados_con_estado`, `test_listado_vacio_muestra_estado_vacio`, `test_sin_event_owner_no_carga_eventos` | Borradores y publicados con estado; vacío; sin rol no carga | Sin API real |
| Redirecciones de sesión | `test_sin_sesion_redirige_a_renovar`, `test_despues_de_renovar_redirige_al_login`, `test_identity_no_disponible_no_redirige` | Sin sesión renueva; tras renovar sin éxito va al login; Identity caída no redirige | No prueba el refresh real |
| Paginación | `test_paginacion_recarga_y_evita_acciones_duplicadas` | Pagina y evita acciones duplicadas | Estado simulado |

**Publicación, cancelación y notificaciones**

| Escenario | Tests exactos | Garantía | Límite |
|---|---|---|---|
| Publicación | `test_publicar_confirma_y_actualiza_el_estado`, `test_publicar_no_se_duplica_mientras_publica`, `test_publicar_conflicto_concurrente_muestra_aviso`, `test_publicar_evento_ajeno_no_encontrado`, `test_publicar_rechaza_fecha_pasada_y_muestra_error_por_campo` | Confirma, actualiza estado, bloquea reenvío, muestra conflicto y rechaza fecha pasada | Sin base ni concurrencia real |
| Cancelación | `test_cancelar_no_modifica_el_evento`, `test_modal_usa_el_texto_aprobado`, `test_confirmacion_no_se_abre_para_publicado`, `test_el_indicador_de_la_url_no_genera_confirmacion`, `test_fallo_del_caso_de_uso_nunca_muestra_confirmacion` | Cierra sin escrituras; texto aprobado; sin confirmación por URL ni por fallo | No prueba clic, foco ni teclado reales |
| Notificaciones one-shot | `test_alta_vuelve_a_mis_eventos_con_notificacion_one_shot`, `test_edicion_vuelve_a_mis_eventos_con_su_mensaje`, `test_publicacion_vuelve_a_mis_eventos_con_su_mensaje`, `test_url_no_genera_confirmacion` | El mensaje aparece una vez, se consume y la URL no lo regenera | No prueba la desaparición visual en el navegador |

**Formulario, validación y rutas**

| Escenario | Tests exactos | Garantía | Límite |
|---|---|---|---|
| Estructura y cableado | `test_formulario_expone_campos_y_confirmacion`, `test_formulario_nuevo_conecta_on_submit_con_crear`, `test_formulario_detalle_conecta_on_submit_con_guardar`, `test_formulario_tiene_no_validate_y_accesibilidad`, `test_descripcion_es_area_de_texto` | Los siete campos, el submit correcto por operación y accesibilidad básica | Render, no DOM real |
| Validación | `test_formulario_muestra_todos_los_errores_y_conserva_valores`, `test_formulario_rechaza_venta_igual_o_posterior_al_inicio`, `test_formulario_acepta_venta_un_segundo_antes_del_inicio`, `test_form_a_datos_rechaza_texto_demasiado_largo`, `test_validar_formulario_rechaza_contenido_invalido`, `test_validar_formulario_acepta_unicode_y_saltos_en_descripcion`, `test_revalidacion_al_cambiar_campo_y_venta_dependiente` | Errores por campo, conserva valores, frontera de venta y texto | Reloj y estado simulados |
| Rutas y contrato | `test_rutas_registradas_sin_panel_admin`, `test_la_ruta_nueva_no_se_toma_como_id`, `test_contrato_http_de_gestion_no_se_modifica`, `test_datos_hostiles_se_vinculan_como_texto` | No hay panel admin; `/nuevo` no se toma como id; el contrato HTTP no cambia; XSS se escapa | No hay HTTP real en este archivo |

### 3.2 Unitario de dominio, casos de uso y API

| Archivo | Tests relevantes | Garantía | Límite |
|---|---|---|---|
| `test_domain_evento.py` | `test_crear_borrador_genera_identidad_y_estado_inicial`, `test_editar_basico_actualiza_campos_y_conserva_identidad`, `test_editar_basico_rechaza_evento_publicado`, `test_publicar_sin_sectores_cambia_estado_una_sola_vez`, `test_validar_publicacion_rechaza_hora_inexistente_por_cambio_de_horario`, `test_crear_borrador_exige_descripcion_y_direccion`, `test_validar_publicacion_valida_el_contenido_almacenado` | Agregado, validaciones, publicación única y contenido | Sin persistencia |
| `test_use_cases_gestion.py` | `test_crear_evento_usa_la_identidad_del_token_y_normaliza`, `test_crear_evento_rechaza_roles_no_autorizados`, `test_admin_edita_borrador_ajeno_sin_cambiar_owner`, `test_editar_publicado_es_409_y_no_escribe`, `test_publicar_valida_el_estado_que_efectivamente_persiste`, `test_publicar_rechaza_doble_publicacion_confirmada`, `test_editar_si_la_update_no_afecta_filas_no_devuelve_exito` | Autorización, propiedad, 409 y estado persistido | Repositorios dobles |
| `test_owner_events_api.py` | `test_matrix_de_acceso`, `test_admin_sin_event_owner_no_puede_usar_la_coleccion`, `test_origin_no_permitido_rechaza_la_mutacion`, `test_campos_internos_no_se_aceptan_por_http`, `test_alta_exige_descripcion_y_direccion`, `test_openapi_documenta_las_cinco_rutas_de_gestion` | Matriz de acceso, Origin, campos internos y contrato | Sin ASGI real |
| `test_alcance_owner.py` | `test_admin_obtiene_alcance_global`, `test_owner_obtiene_solo_su_alcance`, `test_admin_sin_event_owner_no_puede_crear_ni_listar`, `test_roles_de_servicio_no_habilitan_alcance_global` | Alcance global solo para admin; owner acotado | Reglas puras |
| `test_pages_eventos.py` | `test_carga_con_eventos_y_llama_directamente_al_caso_de_uso`, `test_xss_se_vincula_como_texto_y_no_como_html`, `test_no_llama_a_resolve_page_session_ni_redirige`, `test_ruta_events_registrada_sin_tocar_la_raiz` | Catálogo público sin redirect, XSS y ruta | Sin navegador |

### 3.3 Integración

`services/catalog/tests/integration/test_owner_events_api_integracion.py`:

| Escenario | Tests exactos | Garantía | Límite |
|---|---|---|---|
| Alta y listado | `test_owner_crea_y_lista_sus_eventos`, `test_borrador_es_privado_y_publicado_aparece_en_el_catalogo` | El borrador es privado; al publicar aparece en el catálogo | Base real de test, no Docker de la app |
| Admin por id | `test_admin_sin_event_owner_no_puede_usar_la_coleccion`, `test_admin_sin_event_owner_gestiona_un_evento_ajeno` | Admin sin rol no lista ni crea, pero gestiona por id | Sin navegador |
| Propiedad | `test_owner_ajeno_recibe_404` | Owner ajeno recibe 404 | Sin concurrencia |
| Seguridad | `test_token_de_service_nunca_puede_gestionar`, `test_cookie_con_origin_invalido_no_muta` | Token de servicio y Origin inválido no mutan | Configuración de test |
| Idempotencia de edición | `test_reintento_idempotente_de_edicion_no_crea_otro_evento` | Reintentar una edición no crea otro evento | Solo edición; no cubre alta concurrente |
| Doble publicación | `test_doble_publicacion_simultanea_da_200_y_409`, `test_publicacion_repetida_da_409_con_campo` | Una publicación gana y la otra recibe 409 | Dos hilos, no usuarios reales |
| Reglas temporales | `test_limites_temporales_con_reloj_fijo`, `test_venta_anterior_al_inicio_se_publica`, `test_alta_rechaza_venta_igual_o_posterior_al_inicio`, `test_publicacion_rechaza_venta_igual_o_posterior_al_inicio`, `test_hora_local_inexistente_da_409` | Fronteras en zona de referencia, venta estrictamente anterior y hora inexistente | Reloj fijo |
| Validación y SQL | `test_datos_invalidos_no_se_guardan`, `test_inyeccion_en_evento_id_responde_404_sin_tocar_la_tabla`, `test_openapi_y_swagger_en_integracion` | Datos inválidos, inyección y OpenAPI | Motor de test |

Otros archivos de integración del change: `test_use_cases_gestion_integracion.py`, `test_repositorio_eventos_sql_integracion.py`, `test_events_api_integracion.py` y `test_migrations.py` (incluye downgrade). No se reejecutaron en este cierre.

## 4. Matriz manual — 2026-12-01

Resultados informados por quien ejecutó las pruebas en navegador. La columna «Evidencia» distingue observación directa de inferencia.

| Escenario | Resultado | Evidencia | Límite |
|---|---|---|---|
| Edición y persistencia del borrador | El evento `556b92d2-0db7-4381-a7ff-45d992a0a562` quedó con nombre `demo ttl 30 editado` y descripción `validación editada` | Directa: fila en `catalog.evento` y nombre replicado en Sales | No hay traza de la escritura intermedia |
| Notificación de éxito y desaparición al recargar | «Evento guardado correctamente» apareció una vez y desapareció al recargar | Manual; sin traza en logs ni en base | La desaparición visual no quedó registrada en un artefacto |
| Cancelación del modal de publicación | El modal se canceló sin publicar | Manual | **No se afirma ausencia demostrada de escrituras intermedias**: solo se verificó que no hubo cambios netos en la base |
| Privacidad del borrador | Antes de publicar, el evento no aparecía en el catálogo público | Inferida de la sincronización de Sales: el ciclo previo a la publicación contaba 8 eventos | El instante exacto de cada vista no quedó registrado |
| Publicación efectiva | El evento quedó `publicado=true` | Directa: fila en `catalog.evento` | No hay log de la acción de UI |
| Detalle publicado de solo lectura | El detalle se mostró sin edición | Manual | No hay traza en logs ni en base |
| Visibilidad pública y sincronización con Sales | El catálogo público mostró 9 eventos y Sales creó el espejo del evento | Directa: 9 filas publicadas y fila en `sales.estado_venta_evento` | La vista del navegador fue manual |
| Cliente: acceso directo a gestión | Denegado en las tres rutas de gestión: `/owner/events`, `/owner/events/nuevo` y `/owner/events/<id>` | Manual | No hay traza en logs de la denegación |
| Administrador: colección y alta | Denegadas; el detalle publicado sí se permite | Manual; coincide con tests de autorización | No hay traza en logs |
| Segundo organizador | Prueba pendiente: no existe otro usuario con rol `event_owner` | Directa: `identity.usuario_rol` solo tiene a `owner@ticketera.local` | No se crean usuarios ni roles en este cierre |

## 5. Evidencia de auditoría del 2026-12-01

Auditoría de solo lectura sobre la aplicación en Docker y PostgreSQL.

**Base de datos**

- `catalog.evento`: 9 filas, 9 publicadas, sin ids duplicados ni duplicados por nombre + owner + fecha.
- Fila objetivo: `556b92d2-0db7-4381-a7ff-45d992a0a562`, nombre `demo ttl 30 editado`, descripción `validación editada`, `owner_id = b5297d51-a645-4248-bf49-37394d0b326e`, `publicado = true`, `fecha_inicio = 2026-12-15`, `hora_inicio = 20:00`, `lugar = San martín`, `direccion = Mitre 456`, `inicio_venta = 2026-12-10T13:00Z`.
- `catalog.sector`: 0 filas para el evento.
- `sales.estado_venta_evento`: una sola fila para el evento, nombre `demo ttl 30 editado`, estado `HABILITADO`, 0 sectores, 0 asientos, creada a las `17:55:40.676Z`. El `owner_id` de Sales es el provisorio `00000000-0000-4000-8000-000000000001`, previsto por el contrato vigente; no es el owner real de Catalog.
- `sales.inventario_sector` y `sales.reserva`: 0 filas para el evento.
- Las tablas `catalog.log_entry`, `identity.log_entry` y `sales.log_entry` tienen **0 filas**.

**Logs de contenedores**

- Sin errores ni warnings en Catalog, Identity ni Sales durante la franja con actividad.
- Identity: `login_exitoso` a las `17:44:14.751Z`; solicitudes JWKS correctas.
- Catalog: solo `GET /api/v1/events?page=1&size=100` con 200; sin POST, PUT ni acciones de publicación. La UI de gestión llama a los casos de uso directamente y no pasa por la API HTTP.
- Sales: ciclo `17:54:40` con 8 eventos (`creados=0`, `sin_cambios=8`); `17:55:40` con el evento objetivo `creado`, `HABILITADO`, 0 sectores y 0 asientos; `17:56:40` y `17:57:40` con el objetivo `sin_cambios` y 9 eventos en total.

**Constancia de zona horaria:** las marcas de los logs están en UTC. La actividad se observó entre `17:40` y `17:57` UTC, equivalente a `14:40`–`14:57` ART. El pedido original rotuló esa franja como ART; se deja constancia de la diferencia y no se reinterpretan las marcas.

## 6. Resultados registrados

| Comprobación | Resultado | Fecha |
|---|---|---|
| `test_pages_owner_events.py` | 98 casos en verde | 2026-11-30 |
| Suite unitaria de `catalog` | 425 casos en verde | 2026-11-30 |
| `uv run pytest services/catalog/tests` (validatoria final) | 518 pasados, 0 fallidos, 0 omitidos | 2026-12-01 |
| `ruff check` y `ruff format --check` | Limpios (517 archivos formateados) | 2026-12-01 |
| `openspec validate etapa1-catalog-gestion-eventos --strict` | Válido; reejecutado en este cierre | 2026-12-01 |
| `openspec validate --specs --strict` | 33 specs válidas; reejecutado en este cierre | 2026-12-01 |
| Auditoría de solo lectura 01/12 | 9 eventos, 9 publicados, sin duplicados; Identity healthy con TTL 900 | 2026-12-01 |

La suite completa y Ruff se ejecutaron el 2026-12-01 como validación final, con infraestructura
efímera de `testcontainers`, y cerraron en verde. Las validaciones de OpenSpec se repitieron sobre
el cierre documental. No se volvieron a ejecutar pruebas manuales de navegador.

## 7. Hallazgos y limitaciones

- **`log_entry` vacío:** las tres tablas de bitácora están en 0 filas. No hay traza de aplicación persistida. Queda como hallazgo pendiente; no se investiga ni se corrige en este cierre.
- **Discrepancia de hashes:** no concluyente. Ver sección 9.
- **Idempotencia concurrente:** no resuelta. `guardando` solo bloquea el reenvío secuencial; dos submits concurrentes pueden ejecutar el caso de uso dos veces.
- **Segundo organizador:** no existe otro usuario con rol `event_owner`. La prueba de acceso directo de un segundo owner queda pendiente.
- **Renovación entre pestañas:** falló el 2026-11-30 con ambos formularios vacíos. La causa no se determinó y queda fuera de alcance.
- **`auth_refreshed=1`:** no se limpia con TTL 30; el segundo vencimiento redirige al login. Fuera de alcance.
- **Evidencia de navegador:** la publicación, el detalle de solo lectura, la cancelación del modal y la desaparición de la notificación son observaciones manuales sin traza en logs o base. No se afirma ausencia demostrada de escrituras intermedias.
- **Clon limpio:** no se ejecutó el recorrido de `6.2`.
- **Integración con PR #99:** pendiente de resolver solapamientos de navegación y archivos; después habrá que reejecutar las suites y las validaciones.

## 8. Pruebas diferidas y fuera de alcance

El responsable de la feature autorizó el cierre definitivo el 2026-12-01 y decidió diferir por
alcance las verificaciones manuales 6.2 y 9.7b, aceptando el riesgo residual respaldado por la
cobertura automatizada existente. No se presentan como ejecutadas ni aprobadas.

1. **9.7b — descarte en navegador (DIFERIDA, no ejecutada):** descarte del borrador por usuario
   distinto, operación distinta y expiración. Queda cubierta solo por tests unitarios.
2. **6.2 — clon limpio (DIFERIDA, no ejecutada):** login `admin@ticketera.local`, evento ajeno por
   id, edición y publicación sin cambiar `owner_id`, listado propio, segundo owner con 404,
   `/admin/events` inexistente y evento de hoy con hora pasada rechazado. Se suma que no existe un
   segundo usuario `event_owner`.
3. **6.3 — cerrada:** suite completa de `catalog` (518 en verde el 2026-12-01), archivo del change y
   PR contra `service/catalog`.
4. **Segundo organizador:** crear el usuario y asignar el rol se difiere junto con 6.2; no se hace
   sin autorización específica.
5. **Reejecución posterior a la integración con PR #99:** unitarios, integración, Ruff y ambos
   `openspec validate`. Es una intervención posterior, no de este cierre.
6. **UX13–UX25:** se tratarán en una feature posterior. La lista todavía no está en el repositorio;
   este documento solo deja la referencia.

## 9. Discrepancia de hashes

- Hash esperado de los ocho eventos originales: `f865c7dbafd4a8c974c57efe732e1f2b`.
- Hash obtenido en la auditoría del 01/12 al excluir el evento objetivo: `67ebb4e59b93bab6fbfec41a0d0f7e21`.
- No se recuperó la consulta exacta que generó el hash original. La consulta conocida del snapshot completo de nueve eventos usa `md5(string_agg(...))` con columnas, separadores y `coalesce` definidos, pero se desconoce la exclusión, el orden exacto y la sesión/zona horaria original.
- Por lo tanto, **los hashes no son comparables con certeza**. No se concluye que los ocho eventos hayan cambiado ni que estén intactos. La diferencia queda como discrepancia abierta y no como regresión.

## 10. Referencias

- Decisión y alternativas: [ADR-0001](../../docs/adr/0001-preservacion-formulario-renovacion-sesion.md)
- Hechos e inferencias del incidente: [`issues/04`](issues/04-preservacion-borrador-sesion.md)
- Requisito y escenarios: [`spec.md`](../../openspec/specs/catalog/event-management/spec.md)
- Decisiones del change: [`design.md`](../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/design.md)
- Tareas y criterios de cierre: [`tasks.md`](../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/tasks.md)
- Ciclo de documentación y bitácora: [`CONTRIBUTE.md`](../../CONTRIBUTE.md)
