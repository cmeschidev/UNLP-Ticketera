"""El locustfile se importa en un proceso aparte: Locust parchea gevent al importarse."""

import os
import subprocess
import sys

URLS = {
    "SIM_IDENTITY_API": "http://identity:8001",
    "SIM_CATALOG_API": "http://catalog:8002",
    "SIM_SALES_API": "http://sales:8003",
}

INSPECCION = """
from simulador import locustfile as lf
print(lf.CONFIG.corrida, lf.Visitante.weight, lf.Visitante.abstract, lf.ClienteNuevo.weight, lf.ClienteNuevo.abstract)
print(len(lf.TERMINOS) > 0, lf.Visitante.host)
"""


def importar(env):
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("SIM_")} | env
    return subprocess.run([sys.executable, "-c", INSPECCION], env=entorno, capture_output=True, text=True, timeout=120)


def test_importa_con_las_variables_minimas_y_pesos_por_defecto():
    r = importar({**URLS, "SIM_CORRIDA": "prueba1"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.split("\n")[:2] == ["prueba1 9 False 1 False", "True http://catalog:8002"]


def test_pesos_configurados():
    r = importar({**URLS, "SIM_PESO_VISITANTE": "3", "SIM_PESO_CLIENTE": "0"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.split("\n")[0].split()[1:] == ["3", "False", "1", "True"]


def test_sin_una_url_termina_nombrando_la_variable():
    r = importar({k: v for k, v in URLS.items() if k != "SIM_SALES_API"})
    assert r.returncode == 2
    assert "SIM_SALES_API" in r.stderr and "Traceback" not in r.stderr
