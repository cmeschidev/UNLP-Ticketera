# Imágenes de los eventos demo

Imágenes propias de catalog, servidas desde la raíz del frontend (`/eventos/...`). Los eventos guardan
la ruta relativa, por ejemplo `eventos/jazz-tile.jpg`, en `imagen_hero` e `imagen_tile`. Las de
respaldo, para eventos sin imagen, están en los assets compartidos (`assets/eventos/` de la raíz).

Cada foto tiene dos recortes:

- `<tipo>-hero.jpg`: horizontal 16:9 de 960×540, para el hero de la landing.
- `<tipo>-tile.jpg`: póster 4:5 de 600×750, para la tarjeta-boleto.

Salen de las fotos del mockup [`docs/mockups/catalog/fotos/`](../../../../docs/mockups/catalog/fotos/),
de [Wikimedia Commons](https://commons.wikimedia.org/). Son de dominio público o tienen licencia CC BY,
que permite usarlas citando al autor. No se usan fotos con licencia CC BY-SA, porque obligan a compartir
lo derivado con la misma licencia.

| Foto | Recortes | Autor | Licencia | Origen |
|---|---|---|---|---|
| `concierto.jpg` | `concierto-hero.jpg`, `concierto-tile.jpg` | Shixart1985 | CC BY 2.0 | https://commons.wikimedia.org/wiki/File:Live_rock_band_performance_under_stage_lights_during_an_outdoor_festival_in_the_evening.jpg |
| `jazz.jpg` | `jazz-hero.jpg`, `jazz-tile.jpg` | RG72 | CC BY 4.0 | https://commons.wikimedia.org/wiki/File:Koncerto_de_Moreira%27s_Jazz_Band_en_Tjumeno_02.jpg |
| `teatro.jpg` | `teatro-hero.jpg`, `teatro-tile.jpg` | Harrison Keely | CC BY 4.0 | https://commons.wikimedia.org/wiki/File:A_scene_from_the_musical_play_%22Hello,_Dolly!%22_by_Lee_University_Theatre_01.jpg |
| `electronica.jpg` | `electronica-hero.jpg`, `electronica-tile.jpg` | Vyacheslav Argenberg | CC BY 4.0 | https://commons.wikimedia.org/wiki/File:Blue_lights,_dancing,_night_party,_Koh_Chang,_Thailand.jpg |
| `folk.jpg` | `folk-hero.jpg`, `folk-tile.jpg` | Janne Annala | CC BY 3.0 | https://commons.wikimedia.org/wiki/File:Samuli_Putro_at_Haapavesi_Folk_music_festival_2010.jpg |
| `danza.jpg` | `danza-hero.jpg`, `danza-tile.jpg` | Anna Birgit, Théâtre de la Ville (París) | Public domain | https://commons.wikimedia.org/wiki/File:Recueil._Stages,_spectacle_du_London_contemporary_dance_theatre._Photographies_-_Birgit_-_btv1b10613253t_(08_of_13).jpg |

## Cómo se recortaron

Con Pillow, una sola vez, `ImageOps.fit` con remuestreo Lanczos al tamaño de cada recorte, centrado
horizontalmente y al 45 % de la altura (al 15 % en la de folk, que es vertical, para no cortar la cara),
guardado como JPEG progresivo de calidad 82. Para agregar una foto, se recorta igual, se suma a esta
tabla con su autor, licencia y origen, y se referencia desde la semilla o el evento.
