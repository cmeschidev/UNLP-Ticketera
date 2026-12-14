# Changelog de recommendations

Versionado semántico ([semver.org](https://semver.org/lang/es/)). Generado por el skill `semver` a partir de los commits convencionales que tocaron `services/recommendations/`.

## [0.1.0]

### Funcionalidades

- Microservicio de recomendaciones: preferencias de usuario (provincia, ciudad y tipos como array JSONB) y registro de visualizaciones deduplicado por (usuario, evento, minuto), con ventana de 24 h y purga de vistas vencidas. Sin motor de recomendación, caché ni interfaz todavía.
