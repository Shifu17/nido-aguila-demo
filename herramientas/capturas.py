r"""Genera capturas PNG de cada pantalla con datos de prueba (no toca los datos reales).

Uso:  .venv\Scripts\python herramientas\capturas.py <carpeta_de_salida>
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["NIDO_CARPETA"] = tempfile.mkdtemp(prefix="nido_capturas_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from nido_aguila.datos.conexion import abrir  # noqa: E402
from nido_aguila.servicios import ajustes, usuarios  # noqa: E402
from nido_aguila.ui.ajustes import DialogoCategoria  # noqa: E402
from nido_aguila.ui.estilos import QSS  # noqa: E402
from nido_aguila.ui.login import DialogoLogin, DialogoPrimerAdmin  # noqa: E402
from nido_aguila.ui.ventana_principal import VentanaPrincipal  # noqa: E402


def guardar(w: QWidget, salida: Path, nombre: str) -> None:
    w.show()
    QApplication.processEvents()
    w.grab().save(str(salida / f"{nombre}.png"))
    print(salida / f"{nombre}.png")


def main() -> None:
    salida = Path(sys.argv[1] if len(sys.argv) > 1 else "capturas").resolve()
    salida.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    con = abrir()

    guardar(DialogoPrimerAdmin(con), salida, "01_primer_admin")
    usuarios.crear_usuario(con, None, "oscar", "Oscar Elías", "admin", "secreta1")
    admin = usuarios.iniciar_sesion(con, "oscar", "secreta1")
    usuarios.crear_usuario(con, admin, "maria", "María López", "cajero", "cajera1")
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000), (3, 1500), (4, 2000)])
    guardar(DialogoLogin(con), salida, "02_login")

    v = VentanaPrincipal(con, admin)
    guardar(v, salida, "03_inicio")
    v.ir("ajustes")
    pagina = v.paginas.currentWidget()
    for i, nombre in enumerate(["general", "categorias", "hermanos", "conceptos", "usuarios"]):
        pagina.pestanas.setCurrentIndex(i)  # type: ignore[attr-defined]
        guardar(v, salida, f"{4 + i:02d}_ajustes_{nombre}")
    guardar(DialogoCategoria(v, con, admin, ajustes.listar_categorias(con)[5]), salida, "09_editar_categoria")
    con.close()


if __name__ == "__main__":
    main()
