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

from datetime import date  # noqa: E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from nido_aguila.datos.conexion import abrir  # noqa: E402
from nido_aguila.servicios import ajustes, ficha_medica, usuarios  # noqa: E402
from nido_aguila.servicios import jugadores as jug  # noqa: E402
from nido_aguila.servicios.privacidad import html_aviso  # noqa: E402
from nido_aguila.ui import jugadores as ui_jug  # noqa: E402
from nido_aguila.ui.ajustes import DialogoCategoria  # noqa: E402
from nido_aguila.ui.documentos import guardar_pdf  # noqa: E402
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
    v.resize(1366, 768)   # pantalla típica de laptop; el programa abre maximizado
    guardar(v, salida, "03_inicio")
    v.ir("ajustes")
    pagina = v.paginas.currentWidget()
    for i, nombre in enumerate(["general", "categorias", "hermanos", "conceptos", "usuarios"]):
        pagina.pestanas.setCurrentIndex(i)  # type: ignore[attr-defined]
        guardar(v, salida, f"{4 + i:02d}_ajustes_{nombre}")
    guardar(DialogoCategoria(v, con, admin, ajustes.listar_categorias(con)[5]), salida, "09_editar_categoria")

    familias(con, admin)
    v.ir("jugadores")
    pagina_j = v.paginas.currentWidget()
    assert isinstance(pagina_j, ui_jug.PaginaJugadores)
    pagina_j.recargar()
    guardar(v, salida, "10_jugadores")
    pagina_j.pestanas.setCurrentIndex(1)
    guardar(v, salida, "11_tutores")
    pagina_j.pestanas.setCurrentIndex(0)
    ana = jug.listar_tutores(con, "Ana")[0].tutor
    d = ui_jug.DialogoJugador(v, con, admin, tutor_id=ana.id)
    d.nombre.setText("Mateo López")
    d.nacimiento.setText("10/10/2016")
    guardar(d, salida, "12_inscribir_jugador")
    guardar(ui_jug.DialogoTutor(v, con, admin, ana), salida, "13_tutor")
    luis = jug.buscar_jugadores(con, "Luis")[0]
    guardar(ui_jug.DialogoFicha(v, con, admin, luis), salida, "14_ficha_medica")
    guardar(ui_jug.DialogoBaja(v, con, admin, luis), salida, "15_baja")
    pdf = guardar_pdf(html_aviso(ajustes.leer_general(con), ana, jug.hijos_de(con, ana.id or 0)),
                      salida / "16_aviso_privacidad.pdf")
    documento = QPdfDocument()
    documento.load(str(pdf))
    documento.render(0, QSize(850, 1100)).save(str(salida / "16_aviso_privacidad.png"))
    print(salida / "16_aviso_privacidad.png")
    con.close()


def familias(con, admin) -> None:
    """Datos de ejemplo: varias familias, una baja, fichas médicas y certificados."""
    ajustes.guardar_general(con, admin, "Club Nido Águila", 10, 3, "Calle Laguna 245, Col. Las Águilas, Saltillo",
                            "844 410 2030")
    ana = jug.guardar_tutor(con, admin, jug.Tutor(
        None, "Ana López Ramírez", "8441234567", emergencia_nombre="Rosa Ramírez", emergencia_parentesco="Abuela",
        emergencia_telefono="8447654321", consentimiento_fecha="2026-11-20"))
    jose = jug.guardar_tutor(con, admin, jug.Tutor(None, "José Peña Torres", "8180001234",
                                                   consentimiento_fecha="2026-11-28"))
    marta = jug.guardar_tutor(con, admin, jug.Tutor(None, "Marta Cruz Vega", "8445550101",
                                                    emergencia_nombre="Raúl Cruz", emergencia_parentesco="Papá",
                                                    emergencia_telefono="8445550102"))
    alta = date(2026, 2, 1)
    luis = jug.inscribir_jugador(con, admin, ana, "Luis López Ramírez", date(2015, 3, 4), fecha_alta=alta)
    jug.inscribir_jugador(con, admin, ana, "Sofía López Ramírez", date(2013, 8, 20), fecha_alta=alta)
    femenil = next(c.id for c in ajustes.listar_categorias(con) if c.nombre == "Femenil")
    jug.inscribir_jugador(con, admin, ana, "Valeria López Ramírez", date(2011, 1, 9), femenil, fecha_alta=alta)
    mateo = jug.inscribir_jugador(con, admin, jose, "Mateo Peña Ortiz", date(2015, 11, 2), fecha_alta=alta)
    jug.inscribir_jugador(con, admin, jose, "Diego Peña Ortiz", date(2017, 6, 15), fecha_alta=alta)
    jug.inscribir_jugador(con, admin, marta, "Emiliano Cruz", date(2012, 4, 30), fecha_alta=alta)
    baja = jug.inscribir_jugador(con, admin, marta, "Santiago Cruz", date(2014, 9, 12), fecha_alta=alta)
    jug.dar_de_baja(con, admin, baja, "Cambio de domicilio", date(2026, 9, 1))
    ficha_medica.guardar_ficha(con, admin, luis, ficha_medica.Ficha(
        "O+", "Penicilina", "Asma leve", "Salbutamol en crisis", "IMSS", "", "2026-01-10", "2027-01-10"))
    ficha_medica.guardar_ficha(con, admin, mateo, ficha_medica.Ficha(
        "A+", "", "", "", "ISSSTE", "", "2025-11-01", "2026-11-01"))


if __name__ == "__main__":
    main()
