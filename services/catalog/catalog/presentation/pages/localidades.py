"""Localidades argentinas de referencia para los selectores de la landing.

Las 24 provincias y sus ciudades principales. Se usan como base de los selectores para que
siempre haya opciones reales (también para guardar preferencias de lugares sin eventos
publicados); las ciudades que trae el catálogo publicado se suman a esta base. No es un
catálogo cerrado: la API de preferencias acepta cualquier texto (≤ 100 caracteres).
"""

PROVINCIAS_AR: tuple[str, ...] = (
    "Buenos Aires",
    "Catamarca",
    "Chaco",
    "Chubut",
    "Ciudad Autónoma de Buenos Aires",
    "Córdoba",
    "Corrientes",
    "Entre Ríos",
    "Formosa",
    "Jujuy",
    "La Pampa",
    "La Rioja",
    "Mendoza",
    "Misiones",
    "Neuquén",
    "Río Negro",
    "Salta",
    "San Juan",
    "San Luis",
    "Santa Cruz",
    "Santa Fe",
    "Santiago del Estero",
    "Tierra del Fuego",
    "Tucumán",
)

CIUDADES_PRINCIPALES: dict[str, tuple[str, ...]] = {
    "Buenos Aires": ("La Plata", "Mar del Plata", "Bahía Blanca", "Tandil", "San Nicolás", "Pergamino"),
    "Catamarca": ("San Fernando del Valle de Catamarca", "Andalgalá", "Tinogasta", "Belén"),
    "Chaco": ("Resistencia", "Barranqueras", "Presidencia Roque Sáenz Peña", "Villa Ángela"),
    "Chubut": ("Rawson", "Trelew", "Comodoro Rivadavia", "Puerto Madryn", "Esquel"),
    "Ciudad Autónoma de Buenos Aires": ("Ciudad Autónoma de Buenos Aires",),
    "Córdoba": ("Córdoba", "Villa Carlos Paz", "Río Cuarto", "Villa María", "Jesús María"),
    "Corrientes": ("Corrientes", "Goya", "Mercedes", "Paso de los Libres"),
    "Entre Ríos": ("Paraná", "Concordia", "Gualeguaychú", "Concepción del Uruguay"),
    "Formosa": ("Formosa", "Clorinda", "Pirané"),
    "Jujuy": ("San Salvador de Jujuy", "Palpalá", "Libertador General San Martín", "Perico"),
    "La Pampa": ("Santa Rosa", "General Pico", "Toay"),
    "La Rioja": ("La Rioja", "Chilecito", "Chamical"),
    "Mendoza": ("Mendoza", "Godoy Cruz", "Guaymallén", "San Rafael", "San Martín", "Luján de Cuyo"),
    "Misiones": ("Posadas", "Oberá", "Eldorado", "Puerto Iguazú"),
    "Neuquén": ("Neuquén", "San Martín de los Andes", "Villa La Angostura", "Cutral Có"),
    "Río Negro": ("Viedma", "San Carlos de Bariloche", "General Roca", "Cipolletti", "Villa Regina"),
    "Salta": ("Salta", "San Ramón de la Nueva Orán", "Tartagal", "General Güemes"),
    "San Juan": ("San Juan", "Rivadavia", "Chimbas", "Rawson"),
    "San Luis": ("San Luis", "Villa Mercedes", "La Punta", "Merlo"),
    "Santa Cruz": ("Río Gallegos", "Caleta Olivia", "Pico Truncado", "El Calafate"),
    "Santa Fe": ("Santa Fe", "Rosario", "Rafaela", "Venado Tuerto", "Reconquista"),
    "Santiago del Estero": ("Santiago del Estero", "La Banda", "Termas de Río Hondo"),
    "Tierra del Fuego": ("Ushuaia", "Río Grande", "Tolhuin"),
    "Tucumán": ("San Miguel de Tucumán", "Yerba Buena", "Tafí Viejo", "Monteros"),
}


def ciudades_para(provincia: str | None, *, extra: tuple[str, ...] = ()) -> list[str]:
    """Ciudades de una provincia (principales + las del catálogo), sin duplicados."""
    if not provincia:
        todas: list[str] = []
        for cs in CIUDADES_PRINCIPALES.values():
            todas.extend(cs)
        return sorted(set(todas) | set(extra))
    base = list(CIUDADES_PRINCIPALES.get(provincia, ()))
    for c in extra:
        if c not in base:
            base.append(c)
    return sorted(base)
