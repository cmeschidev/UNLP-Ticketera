"""2.3: repositorio SQL contra PostgreSQL real (paginación, orden, propiedad y publicación)."""

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as esperar_futuros
from datetime import UTC, date, datetime, time
from decimal import Decimal
from threading import Event as Senal

import pytest
from sqlalchemy import delete, event, func, insert, select, update
from sqlalchemy.exc import DataError, IntegrityError

from catalog.domain.errors import PublicacionInvalida, SectorNoPertenece
from catalog.domain.evento import ZONA_REFERENCIA, DatosEdicionEvento, Evento
from catalog.domain.repositories import ResultadoPublicacion
from catalog.domain.sector import DatosSector, Sector, generar_asientos
from catalog.infrastructure.models import AsientoRow, EventoRow, SectorRow
from catalog.infrastructure.sql import RepositorioEventosSQL

pytestmark = pytest.mark.integration

FECHA_SEMILLA = date(2026, 12, 21)  # e-1 después de la semilla de la landing
AHORA_PUBLICACION = datetime(2026, 12, 1, 12, 0, tzinfo=ZONA_REFERENCIA)
# Orden por fecha e id tras la semilla de la landing (todas posteriores al 20/12/2026).
SEMILLA_PUBLICADOS = ["e-1", "e-3", "e-2", "e-7", "e-4", "e-8", "e-5", "e-6", "e-9"]
TOTAL_SEMILLA = len(SEMILLA_PUBLICADOS)


@pytest.fixture
def repositorio(engine):
    return RepositorioEventosSQL(engine)


def ids(eventos):
    return [evento.id for evento in eventos]


def test_localidades_solo_publicados_con_provincia(engine, repositorio):
    """Las opciones de zona de la landing salen de todos los publicados, no de una página."""
    with engine.begin() as conn:
        conn.execute(
            insert(EventoRow).values(
                id="loc-1",
                nombre="Con localidad",
                descripcion=None,
                fecha_inicio=FECHA_SEMILLA,
                hora_inicio=time(20, 0),
                lugar="Sala",
                direccion=None,
                ciudad="Rosario",
                provincia="Santa Fe",
                inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                owner_id="o-int",
                publicado=True,
            )
        )
        conn.execute(
            insert(EventoRow).values(
                id="loc-borrador",
                nombre="Borrador con localidad",
                descripcion=None,
                fecha_inicio=FECHA_SEMILLA,
                hora_inicio=time(20, 0),
                lugar="Sala",
                direccion=None,
                ciudad="Mendoza",
                provincia="Mendoza",
                inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                owner_id="o-int",
                publicado=False,
            )
        )
    try:
        mapa = repositorio.localidades()
    finally:
        with engine.begin() as conn:
            conn.execute(delete(EventoRow).where(EventoRow.id.in_(["loc-1", "loc-borrador"])))
    assert mapa["Santa Fe"] == ["Rosario"]
    assert "Mendoza" not in mapa  # el borrador no ofrece su zona


def insertar_evento(engine, id_evento, fecha_inicio, *, publicado=True, owner_id="o-int"):
    sector_id = f"s-{id_evento}"
    with engine.begin() as conn:
        conn.execute(
            insert(EventoRow).values(
                id=id_evento,
                nombre=f"Evento {id_evento}",
                descripcion=None,
                fecha_inicio=fecha_inicio,
                hora_inicio=time(20, 0),
                lugar="Sala de pruebas",
                direccion=None,
                inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                owner_id=owner_id,
                publicado=publicado,
                tipo="concierto",
            )
        )
        conn.execute(
            insert(SectorRow).values(
                id=sector_id,
                evento_id=id_evento,
                nombre="Platea numerada",
                es_numerado=True,
                capacidad=50,
                precio=Decimal("75.00"),
                asientos_por_fila=10,
                orden=0,
            )
        )


def borrar_eventos(engine, eventos):
    with engine.begin() as conn:
        conn.execute(delete(EventoRow).where(EventoRow.id.in_(eventos)))


def datos_edicion(**kwargs):
    datos = {
        "nombre": "Evento editado",
        "descripcion": "Descripción editada",
        "lugar": "Sala editada",
        "direccion": "Calle editada 123",
        "fecha_inicio": date(2026, 12, 19),
        "hora_inicio": time(21, 0),
        "inicio_venta": datetime(2026, 11, 2, tzinfo=UTC),
        "tipo": "concierto",
    }
    datos.update(kwargs)
    return DatosEdicionEvento(**datos)


def test_paginacion_y_total_general(repositorio):
    primera, total = repositorio.listar_publicados(1, 2)

    assert ids(primera) == SEMILLA_PUBLICADOS[:2]
    assert total == TOTAL_SEMILLA

    segunda, total = repositorio.listar_publicados(2, 2)

    assert ids(segunda) == SEMILLA_PUBLICADOS[2:4]
    assert total == TOTAL_SEMILLA

    tercera, total = repositorio.listar_publicados(3, 2)

    assert ids(tercera) == SEMILLA_PUBLICADOS[4:6]
    assert total == TOTAL_SEMILLA


def test_pagina_vacia_conserva_el_total(repositorio):
    eventos, total = repositorio.listar_publicados(6, 2)

    assert eventos == []
    assert total == TOTAL_SEMILLA


def test_orden_por_id_cuando_la_fecha_es_la_misma(engine, repositorio):
    nuevos = ["e-0", "e-a"]
    try:
        for id_evento in nuevos:
            insertar_evento(engine, id_evento, FECHA_SEMILLA)

        eventos, total = repositorio.listar_publicados(1, 3)
    finally:
        borrar_eventos(engine, nuevos)

    assert ids(eventos) == ["e-0", "e-1", "e-a"]
    assert total == TOTAL_SEMILLA + len(nuevos)


def test_evento_no_publicado_no_aparece_ni_se_cuenta(engine, repositorio):
    privado = "e-privado"
    try:
        insertar_evento(engine, privado, date(2026, 12, 1), publicado=False)

        eventos, total = repositorio.listar_publicados(1, 20)
    finally:
        borrar_eventos(engine, [privado])

    assert privado not in ids(eventos)
    assert ids(eventos) == SEMILLA_PUBLICADOS
    assert total == TOTAL_SEMILLA


def test_mapea_owner_id_y_sectores_de_la_semilla(repositorio):
    eventos, _ = repositorio.listar_publicados(1, 1)
    evento = eventos[0]

    assert evento.id == "e-1"
    assert evento.owner_id == "00000000-0000-4000-8000-000000000101"  # owner@ticketera.local en identity
    assert [(sector.id, sector.nombre, sector.precio) for sector in evento.sectores] == [
        ("s-1", "Platea numerada", Decimal("100.00")),
        ("s-2", "Campo no numerado", Decimal("50.00")),
    ]
    assert evento.precio_desde == Decimal("50.00")


def test_intento_de_inyeccion_no_ejecuta_sql_ni_modifica_datos(engine, repositorio):
    sentencias = []

    def capturar(conexion, cursor, sentencia, parametros, contexto, executemany):
        sentencias.append(sentencia)

    event.listen(engine, "before_cursor_execute", capturar)
    try:
        with pytest.raises(TypeError):
            repositorio.listar_publicados("1; DROP TABLE evento", 1)
    finally:
        event.remove(engine, "before_cursor_execute", capturar)

    assert sentencias == []
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == TOTAL_SEMILLA


# ---------------------------------------------------------------------------
# Gestión de eventos del primer PR: propiedad, UPDATE condicional y parametrización.
# El repositorio solo aplica el filtro recibido; los roles los decide el caso de uso del PR 2.
# ---------------------------------------------------------------------------


def test_obtener_por_id_respeta_owner_y_alcance_global(engine, repositorio):
    id_evento = "e-gestion-detalle"
    owner = "o-gestion-detalle"
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 10), publicado=False, owner_id=owner)

        propio = repositorio.obtener_por_id(id_evento, owner)
        ajeno = repositorio.obtener_por_id(id_evento, "o-otro-detalle")
        global_ = repositorio.obtener_por_id(id_evento, None)
    finally:
        borrar_eventos(engine, [id_evento])

    assert propio is not None and propio.owner_id == owner and propio.publicado is False
    assert ajeno is None
    assert global_ is not None and global_.owner_id == owner
    assert [sector.id for sector in global_.sectores] == [f"s-{id_evento}"]


def test_agregar_borrador_lo_hace_visible_solo_al_owner(engine, repositorio):
    evento = Evento.crear_borrador(
        nombre="Borrador nuevo",
        descripcion="Una noche de jazz",
        lugar="Sala nueva",
        direccion="Av. Colón 1234",
        fecha_inicio=date(2026, 12, 18),
        hora_inicio=time(20, 0),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        owner_id="o-gestion-alta",
    )
    try:
        repositorio.agregar(evento)

        guardado = repositorio.obtener_por_id(evento.id, "o-gestion-alta")
        ajeno = repositorio.obtener_por_id(evento.id, "o-otro-alta")
        publicados, _ = repositorio.listar_publicados(1, 100)
    finally:
        borrar_eventos(engine, [evento.id])

    assert guardado is not None and guardado.id == evento.id
    assert guardado.owner_id == "o-gestion-alta" and guardado.publicado is False
    assert guardado.sectores == []
    assert ajeno is None
    assert evento.id not in ids(publicados)


def test_agregar_y_editar_persisten_el_fin(engine, repositorio):
    owner = "o-gestion-fin"
    evento = Evento.crear_borrador(
        nombre="Evento con fin",
        descripcion="Una noche de jazz",
        lugar="Sala nueva",
        direccion="Av. Colón 1234",
        fecha_inicio=date(2026, 12, 18),
        hora_inicio=time(20, 0),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        owner_id=owner,
        fecha_fin=date(2026, 12, 18),
        hora_fin=time(23, 30),
    )
    try:
        repositorio.agregar(evento)
        guardado = repositorio.obtener_por_id(evento.id, owner)
        assert (guardado.fecha_fin, guardado.hora_fin) == (date(2026, 12, 18), time(23, 30))

        assert (
            repositorio.editar(evento.id, owner, datos_edicion(fecha_fin=date(2026, 12, 20), hora_fin=time(1, 0)))
            is True
        )
        editado = repositorio.obtener_por_id(evento.id, owner)
        assert (editado.fecha_fin, editado.hora_fin) == (date(2026, 12, 20), time(1, 0))

        assert repositorio.editar(evento.id, owner, datos_edicion()) is True
        sin_fin = repositorio.obtener_por_id(evento.id, owner)
        assert sin_fin.fecha_fin is None and sin_fin.hora_fin is None
    finally:
        borrar_eventos(engine, [evento.id])


def test_listar_por_owner_prioriza_borradores_y_pagina(engine, repositorio):
    owner = "o-gestion-lista"
    borrador = "e-gestion-borrador"
    publicado = "e-gestion-publicado"
    otro = "e-gestion-ajeno"
    try:
        insertar_evento(engine, borrador, date(2026, 12, 2), publicado=False, owner_id=owner)
        insertar_evento(engine, publicado, date(2026, 12, 1), publicado=True, owner_id=owner)
        insertar_evento(engine, otro, date(2026, 12, 1), publicado=True, owner_id="o-otro-lista")

        primera, total = repositorio.listar_por_owner(owner, 1, 1)
        segunda, total_segunda = repositorio.listar_por_owner(owner, 2, 1)
        publicados, _ = repositorio.listar_publicados(1, 100)
    finally:
        borrar_eventos(engine, [borrador, publicado, otro])

    assert ids(primera) == [borrador]
    assert total == total_segunda == 2
    assert ids(segunda) == [publicado]
    assert borrador not in ids(publicados)
    assert {publicado, otro} <= set(ids(publicados))


def test_editar_condicional_conserva_owner_y_rechaza_publicados(engine, repositorio):
    id_evento = "e-gestion-editar"
    owner = "o-gestion-editar"
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 15), publicado=False, owner_id=owner)

        assert repositorio.editar(id_evento, "o-otro-editar", datos_edicion()) is False
        assert repositorio.editar(id_evento, owner, datos_edicion()) is True
        propio = repositorio.obtener_por_id(id_evento, owner)

        # `None` representa el alcance global que el caso de uso autorizará a un admin.
        assert repositorio.editar(id_evento, None, datos_edicion(nombre="Edición admin")) is True
        editado_por_admin = repositorio.obtener_por_id(id_evento, None)

        with engine.begin() as conn:
            conn.execute(update(EventoRow).where(EventoRow.id == id_evento).values(publicado=True))
        assert repositorio.editar(id_evento, None, datos_edicion()) is False
        final = repositorio.obtener_por_id(id_evento, None)
    finally:
        borrar_eventos(engine, [id_evento])

    assert propio.nombre == "Evento editado"
    assert propio.direccion == "Calle editada 123"
    assert [sector.id for sector in propio.sectores] == [f"s-{id_evento}"]
    assert editado_por_admin.nombre == "Edición admin"
    assert editado_por_admin.owner_id == owner and editado_por_admin.publicado is False
    assert final.publicado is True and final.nombre == "Edición admin" and final.owner_id == owner


def test_publicar_condicional_y_doble_publicacion_simultanea(engine):
    id_evento = "e-gestion-publicar"
    owner = "o-gestion-publicar"
    repositorio = RepositorioEventosSQL(engine)
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 17), publicado=False, owner_id=owner)

        assert repositorio.publicar(id_evento, "o-otro-publicar") is False
        assert repositorio.obtener_por_id(id_evento, None).publicado is False

        def intentar_publicar(_):
            return RepositorioEventosSQL(engine).publicar(id_evento, owner)

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(intentar_publicar, range(2)))

        assert sorted(resultados) == [False, True]
        assert repositorio.publicar(id_evento, None) is False
        final = repositorio.obtener_por_id(id_evento, None)
    finally:
        borrar_eventos(engine, [id_evento])

    assert final.publicado is True and final.owner_id == owner


def test_gestion_con_parametros_hostiles_no_ejecuta_sql(engine, repositorio, capturador_sql):
    id_hostil = "e-1'; DROP TABLE evento; --"
    owner_hostil = "o-1'; --"

    assert repositorio.obtener_por_id(id_hostil, owner_hostil) is None
    propios, total = repositorio.listar_por_owner(owner_hostil, 1, 20)
    assert propios == [] and total == 0
    assert repositorio.editar(id_hostil, owner_hostil, datos_edicion()) is False
    assert repositorio.publicar(id_hostil, owner_hostil) is False

    assert all("DROP TABLE" not in sentencia for sentencia, _ in capturador_sql)
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == TOTAL_SEMILLA


# ---------------------------------------------------------------------------
# Bloque de aplicación y atomicidad: transición única, bloqueo de fila e interleaving.
# ---------------------------------------------------------------------------


def validar_publicacion(evento):
    evento.validar_publicacion(ahora=AHORA_PUBLICACION)


def test_publicacion_atomica_con_alcance_global_no_cambia_owner(engine, repositorio, capturador_sql):
    id_evento = "e-gestion-global"
    owner = "o-gestion-global"
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 17), publicado=False, owner_id=owner)

        assert (
            repositorio.publicar_atomico(id_evento, None, validar=validar_publicacion) is ResultadoPublicacion.PUBLICADO
        )
        assert (
            repositorio.publicar_atomico(id_evento, None, validar=validar_publicacion)
            is ResultadoPublicacion.YA_PUBLICADO
        )
        final = repositorio.obtener_por_id(id_evento, None)
    finally:
        borrar_eventos(engine, [id_evento])

    assert final.publicado is True and final.owner_id == owner
    assert any("FOR UPDATE" in sentencia for sentencia, _ in capturador_sql)


def test_publicacion_atomica_valida_la_edicion_confirmada(engine, repositorio):
    id_evento = "e-gestion-edicion-previa"
    owner = "o-gestion-edicion-previa"
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 17), publicado=False, owner_id=owner)
        datos_tardios = datos_edicion(
            nombre="Venta después del inicio",
            fecha_inicio=date(2026, 12, 17),
            hora_inicio=time(20, 0),
            inicio_venta=datetime(2026, 12, 18, tzinfo=UTC),
        )
        assert repositorio.editar(id_evento, owner, datos_tardios) is True

        with pytest.raises(PublicacionInvalida) as exc:
            repositorio.publicar_atomico(id_evento, owner, validar=validar_publicacion)

        final = repositorio.obtener_por_id(id_evento, owner)
    finally:
        borrar_eventos(engine, [id_evento])

    assert exc.value.campo == "inicio_venta"
    assert final.publicado is False and final.inicio_venta == datos_tardios.inicio_venta


def test_doble_publicacion_atomica_simultanea(engine):
    id_evento = "e-gestion-doble-atomica"
    owner = "o-gestion-doble-atomica"
    repositorio = RepositorioEventosSQL(engine)
    try:
        insertar_evento(engine, id_evento, date(2026, 12, 17), publicado=False, owner_id=owner)

        def intentar(_):
            return RepositorioEventosSQL(engine).publicar_atomico(id_evento, owner, validar=validar_publicacion)

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(intentar, range(2)))

        final = repositorio.obtener_por_id(id_evento, None)
    finally:
        borrar_eventos(engine, [id_evento])

    assert set(resultados) == {ResultadoPublicacion.PUBLICADO, ResultadoPublicacion.YA_PUBLICADO}
    assert final.publicado is True and final.owner_id == owner


def test_publicacion_atomica_bloquea_edicion_concurrente(engine, repositorio):
    id_evento = "e-gestion-interleaving"
    owner = "o-gestion-interleaving"
    en_validacion = Senal()
    liberar = Senal()
    edicion_iniciada = Senal()

    def validar_bloqueante(evento):
        en_validacion.set()
        if not liberar.wait(timeout=15):
            raise AssertionError("La validación no se liberó a tiempo")
        validar_publicacion(evento)

    def editar():
        edicion_iniciada.set()
        return repositorio.editar(id_evento, owner, datos_edicion(nombre="Edición tardía"))

    try:
        insertar_evento(engine, id_evento, date(2026, 12, 17), publicado=False, owner_id=owner)
        with ThreadPoolExecutor(max_workers=2) as pool:
            publicacion = pool.submit(repositorio.publicar_atomico, id_evento, owner, validar=validar_bloqueante)
            assert en_validacion.wait(timeout=15)

            edicion = pool.submit(editar)
            assert edicion_iniciada.wait(timeout=15)
            assert esperar_futuros([edicion], timeout=0.5).done == set()

            liberar.set()
            assert publicacion.result(timeout=15) is ResultadoPublicacion.PUBLICADO
            assert edicion.result(timeout=15) is False

        final = repositorio.obtener_por_id(id_evento, None)
    finally:
        liberar.set()
        borrar_eventos(engine, [id_evento])

    assert final.publicado is True and final.nombre == f"Evento {id_evento}"


# ---------------------------------------------------------------------------
# Sectores y asientos: alta/edición atómicas, reemplazo, cascada y UUID5.
# ---------------------------------------------------------------------------


def datos_sector(**kwargs):
    valores = {
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 25,
        "precio": Decimal("1500.00"),
        "asientos_por_fila": 10,
    }
    valores.update(kwargs)
    return DatosSector(**valores)


def crear_evento(owner_id="o-gestion-sectores", **kwargs):
    datos = {
        "nombre": "Evento con sectores",
        "descripcion": "Una noche de jazz",
        "lugar": "Sala de pruebas",
        "direccion": "Av. Colón 1234",
        "fecha_inicio": date(2026, 12, 18),
        "hora_inicio": time(20, 0),
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
        "owner_id": owner_id,
    }
    datos.update(kwargs)
    return Evento.crear_borrador(**datos)


def asientos_de(engine, sector_id):
    with engine.connect() as conn:
        return conn.execute(
            select(AsientoRow.fila, AsientoRow.numero, AsientoRow.id)
            .where(AsientoRow.sector_id == sector_id)
            .order_by(AsientoRow.fila, AsientoRow.numero)
        ).all()


def test_agregar_con_sectores_persiste_asientos_deterministas(engine, repositorio):
    evento = crear_evento(
        sectores=[
            datos_sector(capacidad=25),
            datos_sector(nombre="Campo", es_numerado=False, capacidad=500, asientos_por_fila=None),
        ]
    )
    try:
        repositorio.agregar(evento)
        guardado = repositorio.obtener_por_id(evento.id, "o-gestion-sectores")
        sector_id = next(sector.id for sector in guardado.sectores if sector.es_numerado)
        filas = asientos_de(engine, sector_id)
    finally:
        borrar_eventos(engine, [evento.id])

    assert [(s.nombre, s.asientos_por_fila) for s in guardado.sectores] == [
        ("Platea", 10),
        ("Campo", None),
    ]
    esperados = generar_asientos(sector_id, 25, 10)
    assert [(fila, numero, id_) for fila, numero, id_ in filas] == [
        (asiento.fila, asiento.numero, asiento.id) for asiento in esperados
    ]
    assert len(filas) == 25


def test_editar_con_sectores_reemplaza_asientos_y_conserva_el_id(engine, repositorio):
    from uuid import uuid4

    evento = crear_evento(sectores=[datos_sector(capacidad=25)])
    try:
        repositorio.agregar(evento)
        sector_id = repositorio.obtener_por_id(evento.id, None).sectores[0].id

        assert (
            repositorio.editar(
                evento.id,
                "o-gestion-sectores",
                datos_edicion(),
                [
                    Sector(
                        id=sector_id,
                        nombre="Platea",
                        es_numerado=True,
                        capacidad=5,
                        precio=Decimal("1500.00"),
                        asientos_por_fila=10,
                    ),
                    Sector(
                        id=str(uuid4()),
                        nombre="Nuevo",
                        es_numerado=True,
                        capacidad=12,
                        precio=Decimal("900.00"),
                        asientos_por_fila=10,
                    ),
                ],
            )
            is True
        )
        guardado = repositorio.obtener_por_id(evento.id, None)
        filas = asientos_de(engine, sector_id)
    finally:
        borrar_eventos(engine, [evento.id])

    assert [sector.id for sector in guardado.sectores][0] == sector_id
    assert [(s.nombre, s.capacidad) for s in guardado.sectores] == [("Platea", 5), ("Nuevo", 12)]
    assert [(fila, numero, id_) for fila, numero, id_ in filas] == [
        (asiento.fila, asiento.numero, asiento.id) for asiento in generar_asientos(sector_id, 5, 10)
    ]
    assert sum(1 for fila in filas) == 5


def test_los_sectores_se_leen_en_el_orden_de_creacion(engine, repositorio):
    datos = [
        DatosSector(nombre="VIP", es_numerado=False, capacidad=100, precio=Decimal("900.00")),
        DatosSector(nombre="Platea", es_numerado=True, capacidad=20, precio=Decimal("500.00"), asientos_por_fila=10),
        DatosSector(nombre="General", es_numerado=False, capacidad=200, precio=Decimal("300.00")),
    ]
    evento = crear_evento(sectores=datos)
    try:
        repositorio.agregar(evento)
        creados = repositorio.obtener_por_id(evento.id, None)

        # Se guarda el orden inverso al de los ids para probar que la lectura no ordena por id.
        por_id = sorted(creados.sectores, key=lambda sector: sector.id)
        invertido = list(reversed(por_id))
        assert repositorio.editar(evento.id, "o-gestion-sectores", datos_edicion(), invertido) is True
        editados = repositorio.obtener_por_id(evento.id, None)
    finally:
        borrar_eventos(engine, [evento.id])

    assert [s.nombre for s in creados.sectores] == ["VIP", "Platea", "General"]
    assert [s.id for s in editados.sectores] == [s.id for s in invertido]
    assert [s.id for s in editados.sectores] != [s.id for s in por_id]


def test_editar_sin_sectores_conserva_configuracion_y_asientos(engine, repositorio):
    evento = crear_evento(sectores=[datos_sector(capacidad=25)])
    try:
        repositorio.agregar(evento)
        sector_id = repositorio.obtener_por_id(evento.id, None).sectores[0].id

        assert repositorio.editar(evento.id, "o-gestion-sectores", datos_edicion(nombre="Editado")) is True
        guardado = repositorio.obtener_por_id(evento.id, None)
        filas = asientos_de(engine, sector_id)
    finally:
        borrar_eventos(engine, [evento.id])

    assert guardado.nombre == "Editado"
    assert [(s.id, s.capacidad) for s in guardado.sectores] == [(sector_id, 25)]
    assert len(filas) == 25


def test_editar_revierte_metadatos_y_sectores_si_un_sector_es_ajeno(engine, repositorio):
    propio = crear_evento(sectores=[datos_sector(capacidad=15)])
    ajeno = crear_evento(owner_id="o-otro", sectores=[datos_sector(capacidad=10)])
    try:
        repositorio.agregar(propio)
        repositorio.agregar(ajeno)
        sector_ajeno = repositorio.obtener_por_id(ajeno.id, None).sectores[0].id
        sector_propio = repositorio.obtener_por_id(propio.id, None).sectores[0].id

        with pytest.raises(SectorNoPertenece):
            repositorio.editar(
                propio.id,
                "o-gestion-sectores",
                datos_edicion(nombre="No debe guardarse"),
                [
                    Sector(
                        id=sector_ajeno,
                        nombre="Robado",
                        es_numerado=True,
                        capacidad=10,
                        precio=Decimal("1.00"),
                        asientos_por_fila=10,
                    )
                ],
            )

        guardado = repositorio.obtener_por_id(propio.id, None)
        filas_propias = asientos_de(engine, sector_propio)
        ajeno_guardado = repositorio.obtener_por_id(ajeno.id, None)
    finally:
        borrar_eventos(engine, [propio.id, ajeno.id])

    # La UPDATE de metadatos ya se había ejecutado: el rollback total la revierte.
    assert guardado.nombre == "Evento con sectores"
    assert [(s.id, s.capacidad) for s in guardado.sectores] == [(sector_propio, 15)]
    assert [(fila, numero, id_) for fila, numero, id_ in filas_propias] == [
        (asiento.fila, asiento.numero, asiento.id) for asiento in generar_asientos(sector_propio, 15, 10)
    ]
    assert [s.id for s in ajeno_guardado.sectores] == [sector_ajeno]


def test_editar_revierte_todo_si_falla_la_persistencia_de_un_sector(engine, repositorio):
    evento = crear_evento(sectores=[datos_sector(capacidad=10)])
    try:
        repositorio.agregar(evento)
        sector_id = repositorio.obtener_por_id(evento.id, None).sectores[0].id

        # Un id de más de 36 caracteres hace fallar el INSERT después de la UPDATE y los DELETE.
        with pytest.raises(DataError):
            repositorio.editar(
                evento.id,
                "o-gestion-sectores",
                datos_edicion(nombre="No debe guardarse"),
                [
                    Sector(
                        id="x" * 40,
                        nombre="Inválido",
                        es_numerado=True,
                        capacidad=10,
                        precio=Decimal("1.00"),
                        asientos_por_fila=10,
                    )
                ],
            )

        guardado = repositorio.obtener_por_id(evento.id, None)
        filas = asientos_de(engine, sector_id)
    finally:
        borrar_eventos(engine, [evento.id])

    assert guardado.nombre == "Evento con sectores"
    assert [(s.id, s.capacidad) for s in guardado.sectores] == [(sector_id, 10)]
    assert [(fila, numero, id_) for fila, numero, id_ in filas] == [
        (asiento.fila, asiento.numero, asiento.id) for asiento in generar_asientos(sector_id, 10, 10)
    ]


def test_editar_con_lista_vacia_elimina_sectores_y_asientos(engine, repositorio):
    evento = crear_evento(sectores=[datos_sector(capacidad=25)])
    try:
        repositorio.agregar(evento)
        sector_id = repositorio.obtener_por_id(evento.id, None).sectores[0].id

        assert repositorio.editar(evento.id, "o-gestion-sectores", datos_edicion(), []) is True
        guardado = repositorio.obtener_por_id(evento.id, None)
        filas = asientos_de(engine, sector_id)
        with engine.connect() as conn:
            sectores = conn.execute(select(SectorRow.id).where(SectorRow.evento_id == evento.id)).all()
    finally:
        borrar_eventos(engine, [evento.id])

    assert guardado.sectores == []
    assert sectores == []
    assert filas == []


def test_borrar_el_evento_elimina_sectores_y_asientos(engine, repositorio):
    evento = crear_evento(sectores=[datos_sector(capacidad=15)])
    repositorio.agregar(evento)
    sector_id = repositorio.obtener_por_id(evento.id, None).sectores[0].id

    borrar_eventos(engine, [evento.id])

    with engine.connect() as conn:
        assert conn.execute(select(SectorRow.id).where(SectorRow.id == sector_id)).first() is None
        assert conn.execute(select(AsientoRow.id).where(AsientoRow.sector_id == sector_id)).first() is None


def test_agregar_es_atomico_si_falla_la_insercion_de_un_sector(engine, repositorio):
    with engine.connect() as conn:
        asientos_semilla = conn.execute(
            select(func.count()).select_from(AsientoRow).where(AsientoRow.sector_id == "s-1")
        ).scalar_one()
    evento = crear_evento(sectores=[datos_sector(capacidad=10)])
    # Fuerza una colisión de clave primaria con el sector demo `s-1` de la semilla.
    evento.sectores = [
        Sector(
            id="s-1", nombre="Colisión", es_numerado=True, capacidad=10, precio=Decimal("1.00"), asientos_por_fila=10
        )
    ]

    with pytest.raises(IntegrityError):
        repositorio.agregar(evento)

    with engine.connect() as conn:
        assert conn.execute(select(EventoRow.id).where(EventoRow.id == evento.id)).first() is None
        assert (
            conn.execute(select(func.count()).select_from(AsientoRow).where(AsientoRow.sector_id == "s-1")).scalar_one()
            == asientos_semilla
        )


def test_el_check_de_sector_exige_layout_para_numerados(engine):
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            insert(SectorRow).values(
                id="s-sin-layout",
                evento_id="e-1",
                nombre="Inválido",
                es_numerado=True,
                capacidad=10,
                precio=Decimal("1.00"),
                asientos_por_fila=None,
                orden=0,
            )
        )


# ---------------------------------------------------------------------------
# Landing: búsqueda por texto y fechas, y campos de tipo e imágenes.
# ---------------------------------------------------------------------------


def test_filtro_por_texto_en_nombre_o_lugar_sin_mayusculas(repositorio):
    from catalog.domain.repositories import FiltroEventos

    por_nombre, total = repositorio.listar_publicados(1, 20, FiltroEventos(texto="JAZZ"))
    por_lugar, _ = repositorio.listar_publicados(1, 20, FiltroEventos(texto="coliseo"))

    assert ids(por_nombre) == ["e-2", "e-6"] and total == 2
    assert ids(por_lugar) == ["e-5"]


def test_filtro_por_rango_inclusivo_y_paginacion(repositorio):
    from catalog.domain.repositories import FiltroEventos

    rango, total = repositorio.listar_publicados(
        1, 20, FiltroEventos(desde=date(2026, 12, 26), hasta=date(2026, 12, 27))
    )
    pagina, total_pagina = repositorio.listar_publicados(2, 1, FiltroEventos(texto="teatro", desde=date(2026, 12, 21)))

    assert ids(rango) == ["e-7", "e-4", "e-8"] and total == 3
    # "teatro": nombre "Obra de teatro" (e-3) y lugares "Teatro Argentino" (e-1, e-9), "Teatro Coliseo" (e-5)
    # y "Anfiteatro del Lago" (e-6): la búsqueda es por subcadena
    assert ids(pagina) == ["e-3"] and total_pagina == 5


@pytest.mark.parametrize("texto", ["%", "_", "' OR 1=1 --", "\\", "e-1'); DELETE FROM evento; --"])
def test_filtro_trata_el_texto_como_literal(engine, repositorio, capturador_sql, texto):
    from catalog.domain.repositories import FiltroEventos

    eventos, total = repositorio.listar_publicados(1, 20, FiltroEventos(texto=texto))

    assert eventos == [] and total == 0
    if len(texto) > 2:  # "%" y "_" aparecen en cualquier sentencia (placeholders y nombres de columna)
        assert all(texto not in sentencia for sentencia, _ in capturador_sql)
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == TOTAL_SEMILLA


def test_filtro_no_incluye_borradores(engine, repositorio):
    from catalog.domain.repositories import FiltroEventos

    try:
        insertar_evento(engine, "e-borrador-jazz", date(2026, 12, 24), publicado=False)
        with engine.begin() as conn:
            conn.execute(update(EventoRow).where(EventoRow.id == "e-borrador-jazz").values(nombre="Jazz secreto"))
        eventos, total = repositorio.listar_publicados(1, 20, FiltroEventos(texto="secreto"))
    finally:
        borrar_eventos(engine, ["e-borrador-jazz"])

    assert eventos == [] and total == 0


def test_mapea_tipo_e_imagenes(repositorio):
    from catalog.domain.evento import TipoEvento

    eventos, _ = repositorio.listar_publicados(1, 1)

    assert eventos[0].tipo is TipoEvento.CONCIERTO
    assert eventos[0].imagen_hero == "eventos/concierto-hero.jpg"
    assert eventos[0].imagen_tile == "eventos/concierto-tile.jpg"


def test_agregar_y_editar_guardan_el_tipo(engine, repositorio):
    borrador = Evento.crear_borrador(
        nombre="Peña",
        descripcion="Folklore",
        lugar="Club",
        direccion="Calle 1",
        fecha_inicio=date(2026, 12, 27),
        hora_inicio=time(18, 0),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        owner_id="o-tipo",
        tipo="folk",
    )
    try:
        repositorio.agregar(borrador)
        guardado = repositorio.obtener_por_id(borrador.id, None)
        assert guardado.tipo.value == "folk" and guardado.imagen_tile is None

        assert repositorio.editar(borrador.id, "o-tipo", datos_edicion(tipo="danza"))
        assert repositorio.obtener_por_id(borrador.id, None).tipo.value == "danza"
    finally:
        borrar_eventos(engine, [borrador.id])
