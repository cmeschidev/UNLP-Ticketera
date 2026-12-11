"""Orquestador contra fakes HTTP de identity y catalog (transporte simulado de httpx, reloj simulado)."""

from dataclasses import replace
from datetime import datetime

import pytest
from fabrica import EVENTO, PRODUCTORA
from fakes import ADMIN, CATALOG, IDENTITY, Fakes

from ticketera_eventos_ar.carga.clientes import CredencialesInvalidas
from ticketera_eventos_ar.carga.orquestador import Servicios, cargar, email_owner
from ticketera_eventos_ar.carga.plan import planificar
from ticketera_eventos_ar.carga.registro import Registro
from ticketera_eventos_ar.lectura import abrir
from ticketera_eventos_ar.modelo import ZONA

AHORA = datetime(2026, 12, 9, 15, 0, tzinfo=ZONA)


@pytest.fixture(scope="module")
def eventos():
    with abrir() as lector:
        return lector.eventos()


def servicios(f: Fakes, password: str = ADMIN[1]) -> Servicios:
    return Servicios(
        IDENTITY, CATALOG, ADMIN[0], password, transporte=f.transporte, dormir=f.reloj.dormir, reloj=f.reloj
    )


async def correr(f, plan, tmp_path, corrida="c1", **kw):
    registro = Registro(tmp_path, corrida)
    # concurrencia 8 para ejercitar el camino en paralelo (el valor por defecto es 1)
    return await cargar(plan, registro, servicios(f, **kw), concurrencia=8), registro


async def test_un_owner_por_productora_y_cada_evento_con_su_token(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=10, semilla=1, borradores=0)
    resultado, registro = await correr(f, plan, tmp_path)
    assert resultado.ok and resultado.publicados == 10
    slugs = {p.evento.productora.id for p in plan.eventos}
    assert resultado.owners_creados == len(slugs)
    for slug in slugs:
        owner = f.usuario_por_email(email_owner(slug, "c1"))
        assert owner and owner["roles"] == ["event_owner"]
    for p in plan.eventos:
        reg = registro.evento(p.evento.id)
        ev = f.eventos[reg["catalog_id"]]
        assert ev["owner"] == f.usuario_por_email(email_owner(p.evento.productora.id, "c1"))["id"]
        assert reg["estado"] == "publicado"


async def test_porcentaje_de_borradores(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=20, semilla=2, borradores=25)
    resultado, _ = await correr(f, plan, tmp_path)
    assert (resultado.publicados, resultado.borradores) == (15, 5)
    assert len(f.publicados()) == 15 and len(f.eventos) == 20


async def test_como_mucho_25_logins_por_ventana_con_40_productoras(tmp_path):
    f = Fakes()
    productoras = [replace(PRODUCTORA, id=f"prod-{i:02d}", nombre=f"Productora {i}") for i in range(40)]
    evs = [replace(EVENTO, id=f"e-{i:04d}", titulo=f"Evento {i}", productora=p) for i, p in enumerate(productoras)]
    plan = planificar(evs, ahora=AHORA, borradores=0)
    resultado, _ = await correr(f, plan, tmp_path)
    assert resultado.ok and resultado.owners_creados == 40
    assert len(f.logins) == 41  # admin + 40 owners
    for t in f.logins:
        assert sum(1 for u in f.logins if t <= u < t + 60) <= 25
    assert f.respuestas_429 == 0
    assert f.reloj.t >= 60  # tuvo que esperar


async def test_un_429_se_espera_y_se_reintenta(eventos, tmp_path):
    f = Fakes()
    f.limite_logins = 0  # el primer login ve 429; después se levanta el límite
    original = f._identity

    def una_vez(request):
        respuesta = original(request)
        if respuesta.status_code == 429:
            f.limite_logins = None
        return respuesta

    f._identity = una_vez
    plan = planificar(eventos, ahora=AHORA, cantidad=2, semilla=1, borradores=0)
    resultado, _ = await correr(f, plan, tmp_path)
    assert resultado.ok
    assert f.reloj.t >= 60


async def test_token_vencido_se_renueva_sin_duplicar(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=3, semilla=1, borradores=0)
    f.vencer_al_crear.add(plan.eventos[0].evento.titulo)
    resultado, _ = await correr(f, plan, tmp_path)
    assert resultado.ok and resultado.publicados == 3
    assert len(f.eventos) == 3
    assert ("POST", "identity.test/api/v1/auth/refresh") in f.llamadas


async def test_un_500_deja_los_demas_cargados(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=10, semilla=1, borradores=0)
    malo = plan.eventos[4].evento
    f.crear_falla[malo.titulo] = 500
    resultado, registro = await correr(f, plan, tmp_path)
    assert resultado.publicados == 9
    assert list(resultado.fallidos) == [malo.id]
    assert resultado.fallidos[malo.id].startswith("crear: 500")
    assert registro.evento(malo.id)["estado"] == "fallido"


async def test_publicacion_rechazada_queda_fallida_con_el_motivo(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=3, semilla=1, borradores=0)
    malo = plan.eventos[0].evento
    f.publicar_falla[malo.titulo] = 409
    resultado, registro = await correr(f, plan, tmp_path)
    assert resultado.fallidos[malo.id] == "publicar: 409: El evento no es válido para publicar"
    assert registro.evento(malo.id)["catalog_id"]


async def test_catalog_caido_marca_todo_como_fallido(eventos, tmp_path):
    f = Fakes()
    f.catalog_caido = True
    plan = planificar(eventos, ahora=AHORA, cantidad=5, semilla=1, borradores=0)
    resultado, registro = await correr(f, plan, tmp_path)
    assert not resultado.ok and len(resultado.fallidos) == 5
    assert all("error de conexión" in m for m in resultado.fallidos.values())
    assert {registro.evento(p.evento.id)["estado"] for p in plan.eventos} == {"fallido"}


async def test_409_al_registrar_un_owner_marca_sus_eventos(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=10, semilla=1, borradores=0)
    slug = plan.eventos[0].evento.productora.id
    f.emails_tomados.add(email_owner(slug, "c1"))
    resultado, _ = await correr(f, plan, tmp_path)
    suyos = {p.evento.id for p in plan.eventos if p.evento.productora.id == slug}
    assert set(resultado.fallidos) == suyos
    assert all("409" in m for m in resultado.fallidos.values())
    assert resultado.publicados == 10 - len(suyos)


async def test_admin_invalido_corta_sin_crear_nada(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=5, semilla=1)
    with pytest.raises(CredencialesInvalidas):
        await correr(f, plan, tmp_path, password="otra")
    assert len(f.usuarios) == 1 and not f.eventos


async def test_reanudar_carga_solo_lo_que_falta_y_publica_lo_creado(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=10, semilla=1, borradores=0)
    # primera pasada: catalog falla en 4 eventos, y uno de ellos queda creado sin publicar
    malos = [p.evento for p in plan.eventos[6:]]
    for ev in malos[:3]:
        f.crear_falla[ev.titulo] = 503
    f.publicar_falla[malos[3].titulo] = 503
    primera, _ = await correr(f, plan, tmp_path)
    assert primera.publicados == 6 and len(primera.fallidos) == 4
    usuarios, creados = len(f.usuarios), len(f.eventos)

    f.crear_falla.clear()
    f.publicar_falla.clear()
    segunda, registro = await correr(f, plan, tmp_path)
    assert segunda.ok
    assert (segunda.publicados, segunda.salteados, segunda.owners_creados) == (4, 6, 0)
    assert len(f.usuarios) == usuarios  # sin owners nuevos
    assert len(f.eventos) == creados + 3  # el creado sin publicar no se vuelve a crear
    assert len(f.publicados()) == 10

    llamadas = len(f.llamadas)
    tercera, _ = await correr(f, plan, tmp_path)
    assert (tercera.publicados, tercera.salteados) == (0, 10)
    assert len(f.llamadas) == llamadas  # nada pendiente: ni login


async def test_otra_corrida_crea_owners_nuevos(eventos, tmp_path):
    f = Fakes()
    plan = planificar(eventos, ahora=AHORA, cantidad=5, semilla=1, borradores=0)
    await correr(f, plan, tmp_path, corrida="c1")
    c2, _ = await correr(f, plan, tmp_path, corrida="c2")
    assert c2.ok and c2.owners_creados == len({p.evento.productora.id for p in plan.eventos})
    assert len(f.eventos) == 10
    assert all(f.usuario_por_email(email_owner(p.evento.productora.id, "c2")) for p in plan.eventos)
