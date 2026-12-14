from fakes import AHORA

from dashboard.application.armar_panel import ArmarPanel
from dashboard.domain import panel as p
from dashboard.settings import ServicioConfigurado
from ticketera_estadisticas import Dependencia, Numero

SERVICIOS = (ServicioConfigurado("identity", "http://identity:8001"), ServicioConfigurado("sales", "http://sales:8003"))
DEP_BASE = Dependencia(nombre="postgres", tipo="base", estado="ok")


class FuenteFalsa:
    def __init__(self, caidos=(), sin_estadisticas=(), mail="ok"):
        self.caidos, self.sin_estadisticas, self.estado_mail = caidos, sin_estadisticas, mail
        self.refrescos = []

    async def salud(self, s, *, refrescar=False):
        self.refrescos.append(refrescar)
        if s.nombre in self.caidos:
            return p.ConsultaSalud(AHORA, False, p.TIMEOUT)
        return p.ConsultaSalud(AHORA, True, None, "ok", (DEP_BASE,))

    async def estadisticas(self, s, *, refrescar=False):
        if s.nombre in self.sin_estadisticas:
            return p.ConsultaEstadisticas(AHORA, False, p.SIN_ESTADISTICAS)
        return p.ConsultaEstadisticas(
            AHORA,
            True,
            None,
            "1.0.0",
            (DEP_BASE, Dependencia(nombre="smtp", tipo="smtp", estado="ok")),
            (Numero(clave="n", etiqueta="N", valor=3),),
        )

    async def mail(self, *, refrescar=False):
        return p.ConsultaMail(AHORA, self.estado_mail)


async def test_todos_responden():
    panel = await ArmarPanel(FuenteFalsa(), SERVICIOS, reloj=lambda: AHORA)()
    assert panel.generado_en == AHORA and panel.mail.estado == "ok"
    assert [s.nombre for s in panel.servicios] == ["identity", "sales"]
    assert all(s.disponible and s.estadisticas.disponibles for s in panel.servicios)
    # Las dependencias del contrato se suman sin repetir las de /health/ready
    assert [d.nombre for d in panel.servicios[0].dependencias] == ["postgres", "smtp"]


async def test_un_servicio_caido_no_afecta_a_los_demas():
    panel = await ArmarPanel(FuenteFalsa(caidos=("identity",)), SERVICIOS)()
    identity, sales = panel.servicios
    assert (identity.disponible, identity.salud.motivo) == (False, p.TIMEOUT)
    assert sales.disponible and sales.estadisticas.disponibles


async def test_servicio_sin_estadisticas_muestra_su_salud():
    panel = await ArmarPanel(FuenteFalsa(sin_estadisticas=("sales",)), SERVICIOS)()
    sales = panel.servicios[1]
    assert sales.disponible and sales.salud.salud == "ok"
    assert sales.estadisticas.motivo == "todavía no publica estadísticas"


async def test_mail_caido():
    panel = await ArmarPanel(FuenteFalsa(mail="caido"), SERVICIOS)()
    assert panel.mail.estado == "caido"


async def test_refrescar_llega_a_la_fuente():
    fuente = FuenteFalsa()
    await ArmarPanel(fuente, SERVICIOS)(refrescar=True)
    assert fuente.refrescos == [True, True]
