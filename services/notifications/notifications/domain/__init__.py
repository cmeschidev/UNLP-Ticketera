"""Capa de dominio de notifications: entidades, value objects, agregados, eventos de dominio y
interfaces de repositorios. Python puro: no depende de Reflex, del ORM ni de la infraestructura.

Responsabilidad del servicio: decidir qué se le avisa a una persona, cuándo y por qué canal, a partir
de los eventos de dominio de los demás servicios y de los envíos directos que pide identity.
"""
