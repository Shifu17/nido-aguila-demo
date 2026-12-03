"""El programa arranca sin abrir ventanas (QT_QPA_PLATFORM=offscreen)."""
from PySide6.QtWidgets import QApplication

from nido_aguila import __version__
from nido_aguila.ui.ventana_principal import VentanaPrincipal


def test_ventana_principal_se_crea():
    app = QApplication.instance() or QApplication([])
    ventana = VentanaPrincipal()
    assert __version__ in ventana.windowTitle()
    assert not ventana.windowIcon().isNull()
    ventana.close()
    assert app is not None
