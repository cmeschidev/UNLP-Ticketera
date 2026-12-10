"""Un dataset mínimo válido en memoria, para variar de a un campo en los tests."""

from datetime import date, datetime, time

from ticketera_eventos_ar.modelo import (
    ZONA,
    Artista,
    Dataset,
    Evento,
    Genero,
    Lugar,
    Metadatos,
    Persona,
    Productora,
    Sector,
)

GENERO = Genero(id="musica/rock", categoria="musica", nombre="rock", tipo_catalog="concierto")
LUGAR = Lugar(
    id="teatro-gran-rex",
    nombre="Teatro Gran Rex",
    direccion="Av. Corrientes 857",
    ciudad="Ciudad Autónoma de Buenos Aires",
    provincia="Ciudad Autónoma de Buenos Aires",
    latitud=-34.6033,
    longitud=-58.3787,
    capacidad=3300,
    capacidad_estimada=False,
    tipo_sala="teatro",
    fuente="real",
    referencia="https://www.wikidata.org/wiki/Q7691917",
)
ARTISTA = Artista(
    id="divididos",
    nombre="Divididos",
    origen="Hurlingham, Buenos Aires",
    generos=("musica/rock",),
    fuente="real",
    referencia="https://www.wikidata.org/wiki/Q3244088",
)
PRODUCTORA = Productora(id="sur-produce", nombre="Sur Produce", perfil="Rock en teatros", fuente="sintetico")
PLATEA = Sector(nombre="Platea", clase="platea", es_numerado=True, precio=45000, filas=100, asientos_por_fila=10)
PULLMAN = Sector(nombre="Pullman", clase="general", es_numerado=False, precio=30000, cupo=1500)
EVENTO = Evento(
    id="e-0001",
    titulo="Divididos en el Teatro Gran Rex",
    descripcion="Una noche de rock en la calle Corrientes.",
    fecha=date(2027, 3, 13),
    hora=time(21, 0),
    inicio_venta=datetime(2027, 2, 1, 10, 0, tzinfo=ZONA),
    lugar=LUGAR,
    productora=PRODUCTORA,
    genero=GENERO,
    artistas=(ARTISTA,),
    sectores=(PLATEA, PULLMAN),
    fuente="sintetico",
)
PERSONA = Persona(
    id="p-001",
    nombre="Lucía Ferraro",
    email="lucia.ferraro@ejemplo.test",
    ciudad="La Plata",
    provincia="Buenos Aires",
    generos=(("musica/rock", 0.8),),
    precio_min=10000,
    precio_max=60000,
    compras_por_anio=4,
    grupo=2,
)
METADATOS = Metadatos(
    version="1.0.0",
    semilla=20261209,
    ventana_desde=date(2027, 1, 1),
    ventana_hasta=date(2027, 12, 31),
    fecha_precios=date(2026, 12, 1),
)


def dataset(**cambios) -> Dataset:
    base = dict(
        metadatos=METADATOS,
        generos=(GENERO,),
        lugares=(LUGAR,),
        artistas=(ARTISTA,),
        productoras=(PRODUCTORA,),
        eventos=(EVENTO,),
        personas=(PERSONA,),
    )
    base.update(cambios)
    return Dataset(**base)
