"""Capa de dominio de sales: entidades, value objects, agregados, eventos de dominio y
interfaces de repositorios. Python puro: no depende de Reflex, del ORM ni de la infraestructura.

Responsabilidad del servicio (se implementa en los changes de dominio): la reserva temporal de butacas (entradas numeradas) y de cupos por zona (no numeradas), la compra de entradas por los clientes sin vender dos veces la misma, las colas de venta para eventos masivos (Etapa III) y los reembolsos.
"""
