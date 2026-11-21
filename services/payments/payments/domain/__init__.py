"""Capa de dominio de payments: entidades, value objects, agregados, eventos de dominio y
interfaces de repositorios. Python puro: no depende de Reflex, del ORM ni de la infraestructura.

Responsabilidad del servicio (se implementa en los changes de dominio): el cobro de las compras de entradas (con una pasarela de pago simulada), su confirmación o rechazo hacia ventas, y las devoluciones de los reembolsos.
"""
