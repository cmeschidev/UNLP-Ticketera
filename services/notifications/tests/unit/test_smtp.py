"""`CanalSmtp` contra un servidor SMTP mínimo en proceso (sin Docker)."""

import email
import socket
import socketserver
import threading
from email import policy

import pytest

from notifications.domain.canales import Canal
from notifications.domain.plantillas import CORTESIA_EMITIDA, MensajeRenderizado
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria
from notifications.domain.renderizado import renderizar
from notifications.infrastructure.email_smtp import CanalSmtp, logo_png
from notifications.infrastructure.resiliencia import crear_breaker

MAIL = MensajeRenderizado(
    canal=Canal.EMAIL, asunto="Tenés una entrada", texto="Hola, texto", html="<p>Hola, <b>html</b></p>"
)


class ServidorSmtp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), ManejadorSmtp)
        self.recibidos: list[tuple[str, list[str], bytes]] = []
        self.rechazar_rcpt = False
        self.codigo_data = 250


class ManejadorSmtp(socketserver.StreamRequestHandler):
    def responder(self, linea: str) -> None:
        self.wfile.write((linea + "\r\n").encode())

    def handle(self) -> None:
        srv: ServidorSmtp = self.server  # type: ignore[assignment]
        remitente, destinatarios = "", []
        self.responder("220 prueba ESMTP")
        while linea := self.rfile.readline():
            comando = linea.decode().strip()
            verbo = comando.split(" ")[0].upper()
            if verbo in ("EHLO", "HELO"):
                self.responder("250 prueba")
            elif verbo == "MAIL":
                remitente = comando.split(":", 1)[1].strip()
                self.responder("250 OK")
            elif verbo == "RCPT":
                if srv.rechazar_rcpt:
                    self.responder("550 no existe")
                else:
                    destinatarios.append(comando.split(":", 1)[1].strip())
                    self.responder("250 OK")
            elif verbo == "DATA":
                self.responder("354 adelante")
                datos = b""
                while (parte := self.rfile.readline()) not in (b".\r\n", b""):
                    datos += parte
                if srv.codigo_data == 250:
                    srv.recibidos.append((remitente, destinatarios, datos))
                    self.responder("250 OK")
                else:
                    self.responder(f"{srv.codigo_data} error")
            elif verbo == "QUIT":
                self.responder("221 chau")
                return
            else:
                self.responder("250 OK")


@pytest.fixture
def servidor():
    srv = ServidorSmtp()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def canal(srv: ServidorSmtp, **kw) -> CanalSmtp:
    host, port = srv.server_address
    return CanalSmtp(host, port, "tiketeAR <no-responder@tiketear.local>", crear_breaker("smtp", None), timeout=2, **kw)


def test_envia_texto_y_html(servidor):
    canal(servidor).enviar("ana@x.com", MAIL)
    [(remitente, destinatarios, datos)] = servidor.recibidos
    assert "no-responder@tiketear.local" in remitente and destinatarios == ["<ana@x.com>"]
    msg = email.message_from_bytes(datos, policy=policy.default)
    assert msg["Subject"] == "Tenés una entrada" and msg["To"] == "ana@x.com"
    assert msg.get_body(("plain",)).get_content().strip() == "Hola, texto"
    assert "<b>html</b>" in msg.get_body(("html",)).get_content()


def test_html_sin_logo_no_lleva_adjuntos(servidor):
    canal(servidor).enviar("ana@x.com", MAIL)
    msg = email.message_from_bytes(servidor.recibidos[0][2], policy=policy.default)
    assert msg.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in msg.walk()] == ["multipart/alternative", "text/plain", "text/html"]


def test_el_logo_va_en_linea_dentro_del_html(servidor):
    mensaje = renderizar(
        CORTESIA_EMITIDA,
        Canal.EMAIL,
        {"evento_nombre": "Recital X", "inicio_evento": "01/12/2026 21:00", "link_registro": "http://x/registro"},
    )
    canal(servidor).enviar("ana@x.com", mensaje)
    msg = email.message_from_bytes(servidor.recibidos[0][2], policy=policy.default)
    tipos = [p.get_content_type() for p in msg.walk()]
    assert tipos == ["multipart/alternative", "text/plain", "multipart/related", "text/html", "image/png"]
    [logo] = [p for p in msg.walk() if p.get_content_type() == "image/png"]
    assert logo["Content-ID"] == "<logo-tiketear>" and logo.get_content_disposition() == "inline"
    assert logo.get_content() == logo_png() and logo_png()[1:4] == b"PNG"
    html = msg.get_body(("html",)).get_content()
    assert 'src="cid:logo-tiketear"' in html and 'alt="tiketeAR"' in html
    assert "Recital X" in msg.get_body(("plain",)).get_content()


def test_direccion_rechazada_es_definitiva(servidor):
    servidor.rechazar_rcpt = True
    with pytest.raises(FallaDefinitiva, match="rechazada"):
        canal(servidor).enviar("nadie@x.com", MAIL)


def test_4xx_es_transitoria_y_5xx_definitiva(servidor):
    servidor.codigo_data = 451
    with pytest.raises(FallaTransitoria, match="451"):
        canal(servidor).enviar("ana@x.com", MAIL)
    servidor.codigo_data = 554
    with pytest.raises(FallaDefinitiva, match="554"):
        canal(servidor).enviar("ana@x.com", MAIL)


def test_sin_servidor_es_transitoria_y_abre_el_circuito():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]  # puerto libre: nadie escucha
    c = CanalSmtp("127.0.0.1", puerto, "x <x@x>", crear_breaker("smtp", None), timeout=1)
    for _ in range(5):
        with pytest.raises(FallaTransitoria):
            c.enviar("ana@x.com", MAIL)
    with pytest.raises(FallaTransitoria, match="circuito abierto"):
        c.enviar("ana@x.com", MAIL)
