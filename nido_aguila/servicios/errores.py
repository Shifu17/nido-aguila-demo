"""Errores que se le muestran tal cual a la persona que usa el programa."""


class ErrorUsuario(Exception):
    """Dato faltante o inválido, o una acción que no se puede hacer. El mensaje va en español."""


class ErrorPermiso(ErrorUsuario):
    """La acción la puede hacer solo un administrador."""
