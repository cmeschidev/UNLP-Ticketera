"""App Reflex de payments: interfaz en :3004 y API FastAPI montada en :8004."""

import reflex as rx

from payments.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from payments.presentation.api.app import create_app
from payments.presentation.pages.checkout import CheckoutState, ResultadoState, checkout_page, resultado_page
from payments.presentation.pages.fake_gateway import FakeGatewayState, fake_gateway_page
from payments.presentation.pages.inicio import InicioState, inicio_page
from payments.presentation.pages.owner import OwnerSaldoState, owner_saldo_page
from payments.presentation.pages.simulador import SimuladorState, simulador_page
from ticketera_logging import configure_logging

configure_logging("payments")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(inicio_page, route="/", title="Pagos | tiketeAR", on_load=InicioState.on_load)
app.add_page(
    fake_gateway_page,
    route="/fake-gw/[gateway]/pagar/[referencia]",
    title="Gateway simulado | tiketeAR",
    on_load=FakeGatewayState.on_load,
)
app.add_page(checkout_page, route="/checkout/[intento_id]", title="Pagar | tiketeAR", on_load=CheckoutState.on_load)
app.add_page(
    resultado_page,
    route="/checkout/[intento_id]/resultado",
    title="Resultado del pago | tiketeAR",
    on_load=ResultadoState.on_load,
)
app.add_page(owner_saldo_page, route="/owner/saldo", title="Mi saldo | tiketeAR", on_load=OwnerSaldoState.on_load)
app.add_page(simulador_page, route="/simulador", title="Simulador de pagos | tiketeAR", on_load=SimuladorState.on_load)
