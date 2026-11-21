"""Tablas del servicio (SQLModel). Este módulo lo importa la app para que
`reflex db makemigrations` las detecte."""

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)
