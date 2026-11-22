"""Capa de dominio de catalog: entidades, value objects, agregados, eventos de dominio y
interfaces de repositorios. Python puro: no depende de Reflex, del ORM ni de la infraestructura.

Responsabilidad del servicio (se implementa en los changes de dominio): los eventos (fecha, horario, lugar e inicio de la venta), los lugares con sus sectores, capacidades y precios, y la publicación de eventos por sus organizadores (`event_owner`).
"""
