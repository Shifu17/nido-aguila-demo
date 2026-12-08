"""Pantalla de respaldos, aviso de la USB en el inicio, restaurar desde el primer arranque y actualizaciones."""
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from nido_aguila.datos.conexion import abrir
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui import login
from nido_aguila.ui import respaldos as ui_resp
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.ventana_principal import VentanaPrincipal


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def mensajes(monkeypatch) -> list[str]:
    textos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui_resp, nombre, lambda _p, t: textos.append(t))
    monkeypatch.setattr(ui_resp, "confirmar", lambda _p, t: textos.append(t) or True)
    return textos


@pytest.fixture
def usb(tmp_path, monkeypatch):
    raiz = tmp_path / "USB"
    raiz.mkdir()
    monkeypatch.setattr(respaldo, "unidades_extraibles", lambda: [raiz])
    return raiz


def test_respaldar_y_elegir_usb(con, admin, mensajes, usb, monkeypatch):
    p = ui_resp.PestanaRespaldos(con, admin)
    assert p.tabla.rowCount() == 0 and "ninguna todavía" in p.estado_usb.text()
    p._ahora()
    assert p.tabla.rowCount() == 1 and "Respaldo hecho" in mensajes[-1]
    monkeypatch.setattr(ui_resp.DialogoUsb, "exec", lambda self: True)
    p._usb()
    assert "se copiarán en" in mensajes[-1] and "conectada en" in p.estado_usb.text()
    assert len(list((usb / respaldo.CARPETA_USB).glob("club_*.db"))) == 1


def test_restaurar_desde_la_lista(con, admin, mensajes):
    restaurado: list[bool] = []
    p = ui_resp.PestanaRespaldos(con, admin, lambda: restaurado.append(True))
    p._restaurar()
    assert "Primero elige" in mensajes[-1]
    p._ahora()
    p.tabla.selectRow(0)
    p._restaurar()
    assert restaurado == [True] and "Vuelve a iniciar sesión" in mensajes[-1]
    assert any("¿Regresar todos los datos" in m for m in mensajes)


def test_ventana_vuelve_al_login_al_restaurar(con, admin, mensajes):
    v = VentanaPrincipal(con, admin)
    v.ir("respaldos")
    assert v.ajustes.pestanas.currentWidget() is v.ajustes.respaldos
    v.ajustes.respaldos._ahora()
    v.ajustes.respaldos.tabla.selectRow(0)
    v.ajustes.respaldos._restaurar()
    assert v.cerrar_sesion_pedido


def test_aviso_de_usb_en_el_inicio(con, admin, cajero):
    class Nav:
        def ir(self, clave):
            self.clave = clave

        def cobrar_a(self, tutor_id): ...
        def estado_de_cuenta(self, tutor_id): ...
        def ver_jugador(self, texto): ...

    nav = Nav()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    assert not p.aviso_respaldo.isHidden() and "USB de respaldos" in p.aviso_respaldo_texto.text()
    assert ui_inicio.PaginaInicio(con, cajero, nav).aviso_respaldo.isHidden()


def test_restaurar_en_el_primer_arranque(con, admin, tmp_path, monkeypatch):
    copia = respaldo.crear(con, "manual")
    nueva = abrir(tmp_path / "pc_nueva" / "club.db")
    try:
        d = login.DialogoPrimerAdmin(nueva)
        monkeypatch.setattr(login, "pedir_respaldo", lambda _p: tmp_path / "no_existe.db")
        d._restaurar()
        assert not d.restaurado and d.mensaje.text()
        monkeypatch.setattr(login, "pedir_respaldo", lambda _p: copia.ruta)
        d._restaurar()
        assert d.restaurado
        assert nueva.execute("SELECT usuario FROM usuarios").fetchone()[0] == "oscar"
    finally:
        nueva.close()


def test_dialogo_de_actualizacion(con, monkeypatch, mensajes):
    n = actualizador.Novedad("9.9.0", "Mejoras", actualizador.DESCARGAS + "x.exe", actualizador.DESCARGAS + "x.sha",
                             10)
    d = ui_resp.DialogoActualizacion(None, n)
    assert any("9.9.0" in e.text() for e in d.findChildren(QLabel))
    # Instalar: primero respalda; si la descarga falla, avisa y no cierra el programa
    def falla(*_a, **_k):
        raise actualizador.ErrorActualizacion("Se cortó la descarga.")
    monkeypatch.setattr(actualizador, "descargar", falla)
    assert not ui_resp.instalar_actualizacion(None, con, n)
    assert mensajes[-1] == "Se cortó la descarga."
    assert [r.tipo for r in respaldo.listar(con)] == ["antes-de-actualizar"]
    # Si todo sale bien, abre el instalador y pide cerrar
    abiertos: list = []
    monkeypatch.setattr(actualizador, "descargar", lambda *_a, **_k: Path("x.exe"))
    monkeypatch.setattr(actualizador, "instalar", abiertos.append)
    assert ui_resp.instalar_actualizacion(None, con, n) and abiertos


def test_buscar_actualizaciones_desde_ajustes(con, admin, mensajes, monkeypatch):
    p = ui_resp.PestanaRespaldos(con, admin)
    monkeypatch.setattr(actualizador, "buscar", lambda: None)
    p._buscar()
    assert "versión más reciente" in mensajes[-1]
    def sin_red():
        raise actualizador.ErrorActualizacion("No se pudo consultar si hay actualizaciones (¿hay internet?).")
    monkeypatch.setattr(actualizador, "buscar", sin_red)
    p._buscar()
    assert "internet" in mensajes[-1]


def test_fecha_en_la_lista(con, admin, monkeypatch, mensajes):
    monkeypatch.setattr(respaldo, "_ahora", lambda: datetime(2026, 12, 4, 19, 5, 0))
    respaldo.automatico(con)
    p = ui_resp.PestanaRespaldos(con, admin)
    fecha, tipo = p.tabla.item(0, 0), p.tabla.item(0, 1)
    assert fecha is not None and tipo is not None
    assert fecha.text() == "04/12/2026 19:05" and tipo.text() == "Automático"


# --- Actualización sola (main.instalar_pendiente) -----------------------------------------

@pytest.fixture
def descargas(monkeypatch, tmp_path) -> tuple[Path, list[tuple[Path, bool]]]:
    """Carpeta de descargas falsa y los instaladores que se abrieron (sin abrir nada de verdad)."""
    carpeta = tmp_path / "descargas"
    carpeta.mkdir()
    abiertos: list[tuple[Path, bool]] = []

    def instalar(ruta: Path, abrir_despues: bool = True) -> None:
        abiertos.append((ruta, abrir_despues))
        actualizador.instalador_abierto = ruta
    monkeypatch.setattr(actualizador, "carpeta_descargas", lambda: carpeta)
    monkeypatch.setattr(actualizador, "instalar", instalar)
    monkeypatch.setattr(actualizador, "instalador_abierto", None)
    return carpeta, abiertos


def test_sin_actualizacion_descargada_no_hace_nada(con, descargas):
    from nido_aguila.main import instalar_pendiente
    assert not instalar_pendiente(con, abrir_despues=False)
    assert descargas[1] == [] and respaldo.listar(con) == []


def test_al_cerrar_respalda_e_instala_sin_reabrir(con, descargas, monkeypatch):
    from nido_aguila.main import instalar_pendiente
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    assert instalar_pendiente(con, abrir_despues=False)
    assert abiertos == [(exe, False)]
    assert [r.tipo for r in respaldo.listar(con)] == ["antes-de-actualizar"]
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "actualización automática"
    # Ya se abrió uno en esta sesión: no se abre otro
    assert not instalar_pendiente(con, abrir_despues=False) and len(abiertos) == 1


def test_al_abrir_se_intenta_una_sola_vez(con, descargas, monkeypatch):
    from nido_aguila.main import instalar_pendiente
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    assert instalar_pendiente(con, abrir_despues=True)
    assert abiertos == [(exe, True)] and actualizador.marca_intento(exe).exists()
    # Si esa instalación falló, el programa se vuelve a abrir: no lo intenta otra vez al abrir...
    monkeypatch.setattr(actualizador, "instalador_abierto", None)
    assert not instalar_pendiente(con, abrir_despues=True) and len(abiertos) == 1
    # ...pero sí al cerrar, que no reabre el programa
    assert instalar_pendiente(con, abrir_despues=False) and abiertos[-1] == (exe, False)


def test_buscador_descarga_sin_avisar_y_sin_red_no_truena(monkeypatch, tmp_path):
    monkeypatch.setattr(actualizador, "descargar_si_hay", lambda c: c / "NidoAguila-Setup-9.9.0.exe")
    assert ui_resp.BuscadorActualizaciones(tmp_path).descargar() == tmp_path / "NidoAguila-Setup-9.9.0.exe"
    def sin_red(_c):
        raise actualizador.ErrorActualizacion("sin internet")
    monkeypatch.setattr(actualizador, "descargar_si_hay", sin_red)
    assert ui_resp.BuscadorActualizaciones(tmp_path).descargar() is None
    hilo = ui_resp.BuscadorActualizaciones(tmp_path).iniciar()
    hilo.join(5)
    assert not hilo.is_alive()
