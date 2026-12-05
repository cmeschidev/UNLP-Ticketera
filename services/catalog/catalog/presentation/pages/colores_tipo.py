"""Color y etiqueta del talón de cada tipo de evento en la landing.

Los tonos salen de `docs/mockups/catalog/landing.svg`, tomados de las fotos de cada tipo. La hoja
`assets/styles/ticketera.css` declara los mismos valores en las clases `tk-boleto--<tipo>`; un test
verifica que coincidan y que el contraste sea de 10:1 o más con el texto principal y de 7:1 o más
con el secundario. Sin tipo, el talón usa el color de la marca y no lleva etiqueta.
"""

from __future__ import annotations

from dataclasses import dataclass

from catalog.domain.evento import TipoEvento

TEXTO_PRINCIPAL = "#e8edf4"  # --tk-color-texto


@dataclass(frozen=True)
class ColorTalon:
    clase: str
    etiqueta: str
    fondo: str
    texto_secundario: str
    perforacion: str


COLORES_TIPO: dict[TipoEvento, ColorTalon] = {
    TipoEvento.CONCIERTO: ColorTalon("tk-boleto--concierto", "Concierto", "#0f3d45", "#c2cfd1", "#638186"),
    TipoEvento.JAZZ: ColorTalon("tk-boleto--jazz", "Jazz", "#4d1520", "#cdbdc1", "#8b676e"),
    TipoEvento.TEATRO: ColorTalon("tk-boleto--teatro", "Teatro", "#4a1545", "#ccbdcb", "#896786"),
    TipoEvento.ELECTRONICA: ColorTalon("tk-boleto--electronica", "Electrónica", "#132f6b", "#bdc5d6", "#66789f"),
    TipoEvento.FOLK: ColorTalon("tk-boleto--folk", "Folk", "#35205e", "#c6c1d2", "#7c6e96"),
    TipoEvento.DANZA: ColorTalon("tk-boleto--danza", "Danza", "#5a1e3c", "#d1c0c8", "#946d80"),
}

COLOR_MARCA = ColorTalon("tk-boleto--marca", "", "#12263f", "#b9c6d8", "#5d7491")


def color_de(tipo: TipoEvento | None) -> ColorTalon:
    """Color del talón del tipo, o el de la marca si el evento no tiene tipo."""
    return COLOR_MARCA if tipo is None else COLORES_TIPO[tipo]


def etiqueta_de(tipo: TipoEvento | str | None) -> str:
    """Nombre del tipo en español para la interfaz (por ejemplo, en el selector del organizador)."""
    if tipo is None or tipo == "":
        return ""
    return COLORES_TIPO[TipoEvento(tipo)].etiqueta
