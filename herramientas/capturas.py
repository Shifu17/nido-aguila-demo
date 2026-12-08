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

from PySide6.QtCore import QEvent, QSize, Qt  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from nido_aguila.datos.conexion import abrir  # noqa: E402
from nido_aguila.servicios import ajustes, ficha_medica, usuarios  # noqa: E402
from nido_aguila.servicios import cargos as cg  # noqa: E402
from nido_aguila.servicios import actualizador, avisos, cobros, respaldo, uniformes  # noqa: E402
from nido_aguila.servicios import inventario as inv  # noqa: E402
from nido_aguila.servicios import jugadores as jug  # noqa: E402
from nido_aguila.servicios.privacidad import html_aviso  # noqa: E402
from nido_aguila.ui import avisos as ui_avisos  # noqa: E402
from nido_aguila.ui import cargos as ui_cargos  # noqa: E402
from nido_aguila.ui import cobro as ui_cobro  # noqa: E402
from nido_aguila.ui import jugadores as ui_jug  # noqa: E402
from nido_aguila.ui import reportes as ui_rep  # noqa: E402
from nido_aguila.ui import respaldos as ui_resp  # noqa: E402
from nido_aguila.ui import uniformes as ui_uni  # noqa: E402
from nido_aguila.ui import utileria as ui_util  # noqa: E402
from nido_aguila.ui.ajustes import DialogoCategoria  # noqa: E402
from nido_aguila.ui.documentos import guardar_pdf  # noqa: E402
from nido_aguila.ui.estilos import QSS  # noqa: E402
from nido_aguila.ui.login import DialogoCodigo, DialogoLogin, DialogoPrimerAdmin, DialogoRecuperar  # noqa: E402
from nido_aguila.ui.ventana_principal import VentanaPrincipal  # noqa: E402


def guardar(w: QWidget, salida: Path, nombre: str) -> None:
    w.show()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # widgets ya reemplazados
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
    guardar(DialogoRecuperar(None, con, "oscar"), salida, "02_recuperar")
    guardar(DialogoCodigo(None, usuarios.generar_codigo_recuperacion(con, admin), "Tu código de recuperación"),
            salida, "02_codigo")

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
    pdf = guardar_pdf(html_aviso(ajustes.leer_general(con), ana, jug.hijos_de(con, ana.id or 0),
                                 ajustes.logos(con)),
                      salida / "16_aviso_privacidad.pdf")
    documento = QPdfDocument()
    documento.load(str(pdf))
    documento.render(0, QSize(850, 1100)).save(str(salida / "16_aviso_privacidad.png"))
    print(salida / "16_aviso_privacidad.png")

    # Cargos: becas, saldos iniciales y la mensualidad del mes
    mateo = jug.buscar_jugadores(con, "Mateo")[0].jugador.id
    cg.asignar_beca(con, admin, mateo, 5000, "Buen promedio escolar", "2026-09")
    luis_id = luis.jugador.id
    filas = [cg.SaldoInicial("mensualidad", f"2026-{m:02d}", p.neto)
             for m, p in zip(range(2, 11), cg.propuestas_saldos(con, luis_id))]
    filas.append(cg.SaldoInicial("mensualidad", "2026-11", 20000))
    cg.capturar_saldos(con, admin, luis_id, filas)
    v.ir("cargos")
    pagina_c = v.paginas.currentWidget()
    assert isinstance(pagina_c, ui_cargos.PaginaCargos)
    guardar(v, salida, "17_generar_cargos")
    cg.generar(con, admin, "mensualidad", cg.periodo_de(date.today()))
    uniforme = cg.concepto_de_tipo(con, "uniforme")
    assert uniforme.id is not None
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(uniforme.id, "Uniforme de juego", "uniforme", 45000, False))
    uniformes.pedir(con, admin, luis_id, uniforme.id, "10", numero_playera="7")
    pagina_c.pestanas.setCurrentIndex(1)
    pagina_c.cuenta.tutor.cargar(ana.id)
    pagina_c.cuenta.cargar()
    guardar(v, salida, "18_estado_de_cuenta")
    guardar(ui_cargos.DialogoCargo(v, con, admin, ana.id or 0), salida, "19_agregar_cargo")
    assert pagina_c.becas is not None and pagina_c.saldos is not None
    pagina_c.pestanas.setCurrentIndex(2)
    pagina_c.becas.cargar()
    guardar(v, salida, "20_becas")
    pagina_c.pestanas.setCurrentIndex(3)
    sofia = jug.buscar_jugadores(con, "Sofía")[0].jugador.id
    pagina_c.saldos.jugador.cargar()
    pagina_c.saldos.jugador.setCurrentIndex(pagina_c.saldos.jugador.findData(sofia))
    guardar(v, salida, "21_saldos_iniciales")

    # Cobro: Ana paga lo de dos hijos y abona al tercero
    v.ir("cobro")
    pagina_k = v.paginas.currentWidget()
    assert isinstance(pagina_k, ui_cobro.PaginaCobro)
    k = pagina_k.cobrar
    k.tutor.setCurrentIndex(k.tutor.findData(ana.id))
    for i in range(k.tabla.rowCount() - 1):
        if i == 1:
            continue          # el uniforme se paga después
        item = k.tabla.item(i, 0)
        assert item is not None
        item.setCheckState(Qt.CheckState.Checked)
    ultimo = k.tabla.rowCount() - 1
    k.campo(ultimo).setText("$200.00")
    k.campo(ultimo).textEdited.emit("$200.00")
    k.recibido.setText(f"{(k._suma() or 0) // 100 + 100}")
    guardar(v, salida, "22_cobrar")
    abonos = k.leer()
    pago = cobros.cobrar(con, usuarios.iniciar_sesion(con, "maria", "cajera1"), ana.id or 0, abonos, "efectivo")
    guardar(ui_cobro.DialogoRecibo(v, con, admin, pago, nuevo=True), salida, "23_recibo_nuevo")
    jose = jug.listar_tutores(con, "José")[0].tutor
    adeudos = cobros.adeudos_de_tutor(con, jose.id or 0)
    otro = cobros.cobrar(con, admin, jose.id or 0, {adeudos[0].id: adeudos[0].saldo}, "transferencia", "SPEI 4471")
    cobros.cancelar_recibo(con, admin, otro, "Era efectivo, no transferencia")
    cobros.cobrar(con, admin, jose.id or 0, {adeudos[0].id: adeudos[0].saldo}, "efectivo")
    k.cargar()
    pagina_k.pestanas.setCurrentIndex(1)
    guardar(v, salida, "24_recibos")
    guardar(ui_cobro.DialogoCancelarRecibo(v, con, admin, cobros.obtener_recibo(con, pago)), salida,
            "25_cancelar_recibo")
    d = ui_cobro.DialogoRecibo(v, con, admin, pago)
    pdf = d.ruta_pdf()
    from nido_aguila.ui.documentos import guardar_recibo_pdf
    guardar_recibo_pdf(d.htmls, salida / "26_recibo.pdf")
    documento = QPdfDocument()
    documento.load(str(salida / "26_recibo.pdf"))
    documento.render(0, QSize(850, 1100)).save(str(salida / "26_recibo.png"))
    print(salida / "26_recibo.png", pdf.name)

    # Inicio con datos: el mes pasado quedó con adeudos vencidos
    cg.generar(con, admin, "mensualidad", cg.sumar_meses(cg.periodo_de(date.today()), -1))
    v.ir("inicio")
    guardar(v, salida, "27_inicio")
    v.resize(1366, 1000)
    guardar(v, salida, "27_inicio_completo")
    v.resize(1366, 768)
    v.buscador.setText("López")
    guardar(v, salida, "28_busqueda")
    v.buscador.setText("0001/26")
    guardar(v, salida, "29_busqueda_folio")

    # Avisos por WhatsApp (el enlace no se abre: solo se anota como enviado)
    ui_avisos.abrir_enlace = lambda _url: True
    v.ir("avisos")
    enviar = v.avisos.enviar
    enviar.dias.setValue(7)
    enviar.tabla.selectRow(0)
    guardar(v, salida, "30_avisos_recordatorio")
    v.avisos.mostrar("adeudo")
    enviar.tabla.selectRow(0)
    enviar.editor._abrir()
    guardar(v, salida, "31_avisos_adeudo")
    v.avisos.pestanas.setCurrentWidget(v.avisos.enviados)
    v.avisos.enviados.tabla.selectRow(0)
    guardar(v, salida, "32_avisos_enviados")
    v.avisos.pestanas.setCurrentWidget(v.avisos.plantillas)
    guardar(v, salida, "33_avisos_plantillas")
    a = avisos.pendientes(con, "adeudo")[0]
    guardar(ui_avisos.DialogoAviso(v, con, admin, a), salida, "34_aviso_desde_inicio")

    # Uniformes: varios pedidos, uno pagado y entregado
    sudadera = ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Sudadera", "uniforme", 38000, False))
    por_nombre = {f.jugador.nombre.split()[0]: f.jugador.id for f in jug.buscar_jugadores(con)}
    for nombre, concepto, talla, n, num in (("Sofía", uniforme.id, "12", 1, "10"), ("Valeria", uniforme.id, "CH", 1, "4"),
                                            ("Mateo", uniforme.id, "10", 1, "9"), ("Diego", uniforme.id, "8", 2, "11"),
                                            ("Emiliano", sudadera, "14", 1, ""), ("Luis", sudadera, "10", 1, "")):
        uniformes.pedir(con, admin, por_nombre[nombre], concepto, talla, n, numero_playera=num)
    emiliano = uniformes.pedidos(con, texto="emiliano")[0]
    cobros.cobrar(con, admin, emiliano.tutor_id, {emiliano.cargo.id: emiliano.saldo}, "efectivo")
    uniformes.entregar(con, admin, emiliano.id)
    v.ir("uniformes")
    v.uniformes.pedidos.estado.setCurrentIndex(3)
    guardar(v, salida, "35_uniformes")
    guardar(ui_uni.DialogoPedido(v, con, admin, por_nombre["Mateo"]), salida, "36_pedido_uniforme")
    v.uniformes.pestanas.setCurrentWidget(v.uniformes.por_talla)
    guardar(v, salida, "37_uniformes_por_talla")

    # Utilería
    for nombre, minimo, hay, notas in (("Balones del 5", 15, 18, "Bodega 1"), ("Balones del 4", 10, 6, "Bodega 1"),
                                       ("Conos", 30, 40, ""), ("Petos", 24, 30, "Naranjas y verdes"),
                                       ("Porterías chicas", 4, 4, "Patio"), ("Botiquín", 2, 1, "Oficina")):
        inv.guardar_articulo(con, admin, None, nombre, minimo, notas, hay)
    ids = {x.nombre: x.id for x in inv.listar_articulos(con)}
    inv.prestar(con, admin, ids["Balones del 5"], 6, "Profe Ramiro (2015)", date.today())
    inv.prestar(con, admin, ids["Petos"], 12, "Profe Laura (Femenil)")
    inv.prestar(con, admin, ids["Conos"], 10, "Profe Ramiro (2015)")
    inv.devolver(con, admin, inv.prestamos(con)[-1].id, 8)
    inv.baja(con, admin, ids["Balones del 5"], 2, "Ponchados")
    v.ir("utileria")
    guardar(v, salida, "38_utileria")
    v.utileria.pestanas.setCurrentWidget(v.utileria.prestamos)
    v.utileria.prestamos.ver_devueltos.setChecked(True)
    guardar(v, salida, "39_prestamos")
    guardar(ui_util.DialogoHistorial(v, con, inv.obtener_articulo(con, ids["Conos"])), salida, "40_historial_utileria")
    guardar(ui_util.DialogoPrestamo(v, con, admin, inv.obtener_articulo(con, ids["Balones del 5"])), salida,
            "41_prestar")
    v.ir("inicio")
    guardar(v, salida, "42_inicio_con_utileria")

    # Etapa 8: reportes en pantalla y en PDF
    ui_rep.abrir_archivo = lambda _ruta: None      # no abrir el visor de PDF al generar las capturas
    v.ir("reportes")
    rep = v.reportes
    rep.desde.setText("01/11/2026")
    rep.cargar()
    rep.tablas.setCurrentIndex(3)
    guardar(v, salida, "43_reporte_ingresos")
    for n, (clave, pestana) in enumerate([("morosos", 0), ("becados", 1), ("altas_bajas", 0), ("corte", 1)]):
        rep.tipo.setCurrentIndex(rep.tipo.findData(clave))
        if clave == "altas_bajas":
            rep.desde.setText("01/01/2026")
            rep.cargar()
        rep.tablas.setCurrentIndex(pestana)
        guardar(v, salida, f"{44 + n}_reporte_{clave}")
    for clave, numero in (("ingresos", 48), ("corte", 49)):
        rep.tipo.setCurrentIndex(rep.tipo.findData(clave))
        rep._pdf()
        documento = QPdfDocument()
        documento.load(str(rep.ruta("pdf")))
        tam = documento.pagePointSize(0).toSize() * 1.4
        documento.render(0, tam).save(str(salida / f"{numero}_reporte_{clave}_pdf.png"))
        print(salida / f"{numero}_reporte_{clave}_pdf.png")
    cajero = usuarios.iniciar_sesion(con, "maria", "cajera1")
    vc = VentanaPrincipal(con, cajero)
    vc.resize(1366, 768)
    vc.ir("reportes")
    guardar(vc, salida, "50_reporte_corte_cajero")

    # Etapa 9: respaldos, USB, actualización y restaurar en una PC nueva
    usb = Path(os.environ["NIDO_CARPETA"]) / "USB_E"
    usb.mkdir(exist_ok=True)
    respaldo.unidades_extraibles = lambda: [usb]
    v.ir("inicio")
    v.inicio.cargar()
    guardar(v, salida, "51_inicio_aviso_usb")
    respaldo.automatico(con)
    respaldo.crear(con, "manual")
    respaldo.marcar_usb(con, admin, usb)
    v.ir("respaldos")
    v.ajustes.respaldos.cargar()
    guardar(v, salida, "52_respaldos")
    guardar(ui_resp.DialogoUsb(v, [usb]), salida, "53_elegir_usb")
    guardar(ui_resp.DialogoActualizacion(v, actualizador.Novedad(
        "1.1.0", "- Reporte de asistencia\n- Arreglos en el recibo", actualizador.DESCARGAS + "x.exe",
        actualizador.DESCARGAS + "x.exe.sha256", 35_000_000)), salida, "54_actualizacion")
    nueva = abrir(Path(os.environ["NIDO_CARPETA"]) / "pc_nueva" / "club.db")
    guardar(DialogoPrimerAdmin(nueva), salida, "55_primer_admin_restaurar")
    nueva.close()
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
