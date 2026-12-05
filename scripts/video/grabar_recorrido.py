"""Graba en video el recorrido principal de tiketeAR con Playwright y el Edge instalado.

Uso, con el stack levantado (`docker compose up --build`) y los datos demo recién creados:

    uv run --no-project --with playwright python scripts/video/grabar_recorrido.py

La primera vez hace falta el ffmpeg de Playwright para grabar video (con un antivirus que intercepta
TLS, anteponer `NODE_OPTIONS=--use-system-ca`):

    uv run --no-project --with playwright playwright install ffmpeg

Cada corrida crea y publica un evento nuevo del owner demo ("Recital del video HHMM") y compra dos
entradas de "Noche electrónica" con el cliente demo.

El video queda en `scripts/video/salida/` (WebM, 1280×720). No descarga navegadores: usa el canal
`msedge`. Variables opcionales: `TIKETEAR_VIDEO_PAUSA` (segundos de pausa por pantalla, 2.5 por
defecto) y `TIKETEAR_VIDEO_VISIBLE=1` para ver el navegador mientras graba.

Recorrido:
1. `/events` como visitante: hero, grilla y búsquedas.
2. Un evento en sales, login como cliente, reserva, pago en la pasarela de prueba y "Mis entradas".
3. El organizador: "Mis eventos", un borrador sin tipo (aviso), con tipo, y su publicación.
4. El admin: usuarios y solicitudes de roles.
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

CATALOG = "http://localhost:3002"
IDENTITY = "http://localhost:3001"
SALES = "http://localhost:3003"
SALIDA = Path(__file__).resolve().parent / "salida"
PAUSA = float(os.environ.get("TIKETEAR_VIDEO_PAUSA", "2.5"))
ESPERA = 30_000  # ms: Reflex tarda en hidratar la primera vez
EVENTO = "e-7"  # Noche electrónica: sector general "Pista"
SECTOR = "Pista"
NOMBRE_EVENTO = f"Recital del video {datetime.now():%H%M}"

USUARIOS = {
    "cliente": ("cliente@ticketera.local", "demo1234"),
    "owner": ("owner@ticketera.local", "demo1234"),
    "admin": ("admin@ticketera.local", "admin1234"),
}

ROTULO_JS = """(texto) => {
  let r = document.getElementById('tk-video-rotulo');
  if (!r) {
    r = document.createElement('div');
    r.id = 'tk-video-rotulo';
    Object.assign(r.style, {
      position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)', zIndex: 2147483647,
      background: 'rgba(13, 17, 23, 0.92)', color: '#e8edf4', border: '1px solid #4fa8dc',
      borderRadius: '999px', padding: '10px 22px', font: '600 18px system-ui, sans-serif',
      boxShadow: '0 6px 24px rgba(0,0,0,.45)', pointerEvents: 'none', maxWidth: '90vw', textAlign: 'center',
    });
    document.body.appendChild(r);
  }
  r.textContent = texto;
}"""


def pausa(page: Page, factor: float = 1.0) -> None:
    page.wait_for_timeout(int(PAUSA * 1000 * factor))


def rotulo(page: Page, texto: str, factor: float = 1.0) -> None:
    """Muestra el paso actual sobre la página y deja tiempo para leerlo."""
    print(f"· {texto}")
    page.evaluate(ROTULO_JS, texto)
    pausa(page, factor)


def ir(page: Page, url: str, listo: str) -> None:
    """Navega y espera un texto de la página, señal de que Reflex ya hidrató."""
    page.goto(url)
    expect(page.get_by_text(listo).first).to_be_visible(timeout=ESPERA)


def login(page: Page, quien: str, siguiente: str) -> None:
    email, password = USUARIOS[quien]
    page.context.clear_cookies()
    ir(page, f"{IDENTITY}/login?next={siguiente}", "Ingresar")
    rotulo(page, f"Ingreso como {quien}: {email}", 0.6)
    page.locator('input[name="email"]').fill(email)
    page.locator('input[name="password"]').fill(password)
    page.get_by_role("button", name="Ingresar").click()
    page.wait_for_url(lambda url: not url.startswith(f"{IDENTITY}/login"), timeout=ESPERA)


def visitante(page: Page) -> None:
    ir(page, f"{CATALOG}/events", "Próximos eventos")
    rotulo(page, "tiketeAR: la entrada es el catálogo de eventos", 1.4)
    page.mouse.wheel(0, 650)
    rotulo(page, "Cada boleto lleva la foto y el color de su tipo de evento", 1.2)
    page.mouse.wheel(0, -650)

    buscar = page.locator('input[name="q"]')
    buscar.click()
    buscar.press_sequentially("jazz", delay=120)
    page.get_by_role("button", name="Buscar").click()
    expect(page.get_by_text("Resultados de la búsqueda")).to_be_visible(timeout=ESPERA)
    rotulo(page, "Búsqueda por nombre o lugar: «jazz»")

    buscar.fill("")
    page.locator('input[name="desde"]').fill("2026-12-26")
    page.locator('input[name="hasta"]').fill("2026-12-27")
    pausa(page, 0.4)
    page.get_by_role("button", name="Buscar").click()
    page.wait_for_url("**desde=2026-12-26**", timeout=ESPERA)
    expect(page.get_by_text("Noche electrónica").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "Búsqueda por fechas: del 26 al 27 de diciembre")

    ir(page, f"{CATALOG}/events?q=rock%20en%20Quilmes", "No encontramos eventos")
    rotulo(page, "Sin resultados: la página lo dice y ofrece volver a todos")


def compra(page: Page) -> None:
    login(page, "cliente", f"{SALES}/eventos/{EVENTO}")
    expect(page.get_by_role("button", name="Reservar")).to_be_visible(timeout=ESPERA)
    rotulo(page, "El evento en sales: sectores, precios y disponibilidad")

    mas = page.get_by_role("button", name=f"Una entrada más de {SECTOR}")
    mas.click()
    page.wait_for_timeout(400)
    mas.click()
    rotulo(page, "Elijo dos entradas de «Pista»")
    page.get_by_role("button", name="Reservar").click()

    page.wait_for_url("**/reservas/**", timeout=ESPERA)
    expect(page.get_by_role("button", name="Pagar")).to_be_visible(timeout=ESPERA)
    rotulo(page, "La reserva aparta las entradas por 10 minutos")
    page.get_by_role("button", name="Pagar").click()

    expect(page.get_by_text("Elegí el medio de pago")).to_be_visible(timeout=ESPERA)
    rotulo(page, "payments: elijo un medio de pago")
    page.get_by_text("Elegí el medio de pago").locator("xpath=following::button[not(@disabled)][1]").click()

    expect(page.get_by_role("button", name="Aprobar").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "Pasarela de prueba: apruebo el pago")
    page.get_by_role("button", name="Aprobar").first.click()

    page.wait_for_url(lambda url: "fake-gw" not in url, timeout=ESPERA)
    pausa(page, 1.2)
    rotulo(page, "Pago aprobado: sales emite las entradas")

    ir(page, f"{SALES}/mis-entradas", "Ver la entrada")
    rotulo(page, "«Mis entradas»: las entradas del cliente", 1.3)


def organizador(page: Page) -> None:
    login(page, "owner", f"{CATALOG}/owner/events")
    expect(page.get_by_text("Mis eventos").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "El organizador ve sus eventos: borradores y publicados", 1.2)

    page.get_by_role("link", name="Nuevo evento").first.click()
    expect(page.get_by_role("button", name="Guardar borrador")).to_be_visible(timeout=ESPERA)
    rotulo(page, "Nuevo evento: completo el formulario", 0.8)

    fecha = (datetime.now() + timedelta(days=40)).date()
    venta = datetime.now() + timedelta(days=1)
    campos = {
        "nombre": NOMBRE_EVENTO,
        "descripcion": "Un evento creado durante la grabación del recorrido.",
        "lugar": "Teatro Argentino",
        "direccion": "Av. 51 entre 9 y 10",
    }
    for nombre, valor in campos.items():
        page.locator(f'[name="{nombre}"]').fill(valor)
    page.locator('[name="fecha_inicio"]').fill(fecha.isoformat())
    page.locator('[name="hora_inicio"]').fill("21:00")
    page.locator('[name="inicio_venta"]').fill(venta.strftime("%Y-%m-%dT%H:%M"))
    pausa(page, 0.6)

    page.get_by_role("button", name="Guardar borrador").click()
    expect(page.get_by_text("Elegí el tipo del evento").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "Sin tipo de evento no se puede guardar")

    page.locator('[name="tipo"]').select_option("concierto")
    rotulo(page, "Elijo el tipo: concierto", 0.7)
    page.get_by_role("button", name="Guardar borrador").click()

    expect(page.get_by_text("Evento guardado correctamente")).to_be_visible(timeout=ESPERA)
    rotulo(page, "Borrador guardado: vuelve a «Mis eventos»")
    page.get_by_role("link", name=NOMBRE_EVENTO).click()
    expect(page.get_by_role("button", name="Publicar evento")).to_be_visible(timeout=ESPERA)
    rotulo(page, "El borrador se puede seguir editando o publicar", 0.8)
    page.get_by_role("button", name="Publicar evento").click()
    dialogo = page.get_by_role("dialog")
    expect(dialogo).to_be_visible(timeout=ESPERA)
    rotulo(page, "Publicar pide confirmación", 0.8)
    dialogo.get_by_role("button", name="Publicar evento").click()
    expect(page.get_by_text("Publicado").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "Publicado: queda en solo lectura y aparece en el catálogo", 1.2)


def administrador(page: Page) -> None:
    login(page, "admin", f"{IDENTITY}/admin/usuarios")
    expect(page.get_by_text("owner@ticketera.local").first).to_be_visible(timeout=ESPERA)
    rotulo(page, "El admin administra los usuarios y sus roles", 1.3)
    ir(page, f"{IDENTITY}/admin/solicitudes", "Solicitudes")
    rotulo(page, "Y aprueba o rechaza las solicitudes de roles", 1.3)
    ir(page, f"{CATALOG}/events", "Próximos eventos")
    rotulo(page, "Fin del recorrido", 1.2)


def main() -> int:
    SALIDA.mkdir(exist_ok=True)
    temporal = SALIDA / "_grabando"
    shutil.rmtree(temporal, ignore_errors=True)
    with sync_playwright() as pw:
        navegador = pw.chromium.launch(channel="msedge", headless=os.environ.get("TIKETEAR_VIDEO_VISIBLE") != "1")
        contexto = navegador.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(temporal),
            record_video_size={"width": 1280, "height": 720},
            locale="es-AR",
            timezone_id="America/Argentina/Buenos_Aires",
        )
        page = contexto.new_page()
        ok = True
        try:
            for paso in (visitante, compra, organizador, administrador):
                paso(page)
        except Exception as exc:  # noqa: BLE001 - se informa y se conserva el video parcial
            ok = False
            page.screenshot(path=str(SALIDA / "error.png"))
            print(f"El recorrido se cortó: {type(exc).__name__}: {exc}", file=sys.stderr)
        finally:
            video = page.video
            contexto.close()
            navegador.close()
        destino = SALIDA / f"recorrido-{datetime.now():%Y%m%d-%H%M}{'' if ok else '-parcial'}.webm"
        Path(video.path()).replace(destino)
        shutil.rmtree(temporal, ignore_errors=True)
        print(f"Video: {destino}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
