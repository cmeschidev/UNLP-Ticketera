"""Locustfile del simulador: conecta Locust con los escenarios de `simulador.escenarios`.

    SIM_IDENTITY_API=... SIM_CATALOG_API=... SIM_SALES_API=... locust -f simulador/locustfile.py

La lógica está en `escenarios.py`; acá solo se adapta el cliente de Locust, se fijan los pesos y, al
terminar, se evalúan los umbrales y se fija el código de salida.
"""

from __future__ import annotations

import logging
import random
import sys
from contextlib import contextmanager

from locust import HttpUser, between, events, task
from locust.exception import StopUser

from simulador import config as configuracion
from simulador.busqueda import Buscador, terminos_del_dataset
from simulador.escenarios import ClienteNuevo as Cuenta
from simulador.escenarios import Navegacion, UsuarioDetenido
from simulador.umbrales import Umbrales, evaluar

log = logging.getLogger("simulador")

try:
    CONFIG = configuracion.leer()
except configuracion.ConfigError as exc:
    print(f"simulador: {exc}", file=sys.stderr)
    sys.exit(2)

TERMINOS = terminos_del_dataset()


class _Respuesta:
    """Adapta la respuesta de Locust (`catch_response=True`) al protocolo de los escenarios."""

    def __init__(self, r):
        self._r = r
        self.status_code = r.status_code

    def json(self):
        return self._r.json()

    def success(self):
        self._r.success()

    def failure(self, motivo):
        self._r.failure(motivo)

    def renombrar(self, nombre):
        self._r.request_meta["name"] = nombre


class _Cliente:
    def __init__(self, client, timeout: float):
        self._client = client
        self._timeout = timeout

    @contextmanager
    def pedir(self, metodo, url, *, nombre, params=None, json=None, headers=None):
        with self._client.request(
            metodo,
            url,
            name=nombre,
            params=params,
            json=json,
            headers=headers,
            timeout=self._timeout,
            catch_response=True,
        ) as r:
            yield _Respuesta(r)


class _Navegante(HttpUser):
    abstract = True
    host = CONFIG.catalog_api
    wait_time = between(1, 5)

    def on_start(self):
        self.cliente = _Cliente(self.client, CONFIG.timeout_s)
        rng = random.Random()
        self.navegacion = Navegacion(
            self.cliente, CONFIG, Buscador(TERMINOS, CONFIG.busquedas_sin_resultado, CONFIG.corrida, rng), rng
        )

    @task(4)
    def portada(self):
        self.navegacion.portada()

    @task(2)
    def pagina_siguiente(self):
        self.navegacion.pagina_siguiente()

    @task(3)
    def buscar(self):
        self.navegacion.buscar()

    @task(3)
    def detalle(self):
        self.navegacion.detalle()


class Visitante(_Navegante):
    """Visitante anónimo del catálogo."""

    abstract = CONFIG.peso_visitante == 0
    weight = CONFIG.peso_visitante or 1


class ClienteNuevo(_Navegante):
    """Cliente que se registra, inicia sesión, navega y consulta sus entradas."""

    abstract = CONFIG.peso_cliente == 0
    weight = CONFIG.peso_cliente or 1

    def on_start(self):
        super().on_start()
        self.cuenta = Cuenta(self.cliente, CONFIG)
        try:
            self.cuenta.alta()
        except UsuarioDetenido as exc:
            log.info("cliente %s detenido: %s", self.cuenta.email, exc)
            raise StopUser() from None

    @task(1)
    def mis_entradas(self):
        self.cuenta.mis_entradas()


@events.init.add_listener
def _al_iniciar(environment, **_):
    log.info(
        "corrida %s: identity %s, catalog %s, sales %s, pesos visitante %d / cliente %d",
        CONFIG.corrida,
        CONFIG.identity_api,
        CONFIG.catalog_api,
        CONFIG.sales_api,
        CONFIG.peso_visitante,
        CONFIG.peso_cliente,
    )


@events.quitting.add_listener
def _al_terminar(environment, **_):
    total = environment.stats.total
    p95 = total.get_response_time_percentile(0.95) if total.num_requests else None
    resultado = evaluar(total.num_requests, total.num_failures, p95, Umbrales(CONFIG.p95_ms, CONFIG.max_errores))
    (log.info if resultado.paso else log.error)("corrida %s: %s", CONFIG.corrida, resultado.informe())
    environment.process_exit_code = 0 if resultado.paso else 1
