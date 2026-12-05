"""Documentos para imprimir: HTML → PDF tamaño carta, impresora y vista previa.

La hoja de recibos lleva dos copias, cada una en media carta con una línea para recortar. El PDF, la
impresora y la vista previa usan la misma función de dibujo, así se ven igual.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QSizeF, Qt, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen,
                           QTextDocument)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QWidget

RESOLUCION = 96   # la misma con la que QTextDocument acomoda el texto: así 10 pt miden 10 pt


def guardar_pdf(html: str, ruta: Path, margen_mm: float = 15, horizontal: bool = False) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    escritor = QPdfWriter(str(ruta))
    escritor.setResolution(RESOLUCION)
    escritor.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
    if horizontal:
        escritor.setPageOrientation(QPageLayout.Orientation.Landscape)
    escritor.setPageMargins(QMarginsF(margen_mm, margen_mm, margen_mm, margen_mm), QPageLayout.Unit.Millimeter)
    escritor.setTitle(ruta.stem)
    documento = QTextDocument()
    documento.setDocumentMargin(0)
    # Con tamaño de página propio, Qt no agrega márgenes extra ni número de página.
    documento.setPageSize(QSizeF(escritor.width(), escritor.height()))
    documento.setHtml(html)
    documento.print_(escritor)
    return ruta


def abrir_archivo(ruta: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))


def abrir_enlace(url: str) -> bool:
    """Abre una dirección de internet (por ejemplo, wa.me) con el programa que tenga Windows para ella."""
    return QDesktopServices.openUrl(QUrl(url, QUrl.ParsingMode.StrictMode))


# --- Hoja con dos recibos (media carta cada uno) -------------------------------------------

MARGEN_RECIBO_MM = 10
CORTE = 24        # espacio (en puntos de 96 dpi) alrededor de la línea para recortar


def _pintar_mitades(pintor: QPainter, ancho: float, alto: float, htmls: list[str]) -> None:
    """Dibuja cada HTML en su mitad de la hoja. Medidas a 96 dpi; si no cabe, se reduce para que quepa."""
    mitad = alto / 2
    for i, html in enumerate(htmls[:2]):
        documento = QTextDocument()
        documento.setDocumentMargin(0)
        documento.setTextWidth(ancho)
        documento.setHtml(html)
        disponible = mitad - CORTE / 2
        escala = min(1.0, disponible / max(1.0, documento.size().height()))
        if escala < 1:
            documento.setTextWidth(ancho / escala)     # que al reducirlo siga ocupando todo el ancho
            escala = min(escala, disponible / documento.size().height(), ancho / documento.size().width())
        pintor.save()
        pintor.translate(0, i * (mitad + CORTE / 2))
        pintor.scale(escala, escala)
        documento.drawContents(pintor)
        pintor.restore()
    pluma = QPen(QColor("#9aa4b2"))
    pluma.setStyle(Qt.PenStyle.DashLine)
    pintor.setPen(pluma)
    pintor.drawLine(QPointF(0, mitad), QPointF(ancho, mitad))


def _pintar_en(dispositivo: QPdfWriter | QPrinter, htmls: list[str]) -> None:
    escala = dispositivo.logicalDpiX() / RESOLUCION
    pintor = QPainter(dispositivo)
    pintor.scale(escala, escala)
    _pintar_mitades(pintor, dispositivo.width() / escala, dispositivo.height() / escala, htmls)
    pintor.end()


def _pagina_carta(dispositivo: QPdfWriter | QPrinter) -> None:
    dispositivo.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
    dispositivo.setPageOrientation(QPageLayout.Orientation.Portrait)
    m = MARGEN_RECIBO_MM
    dispositivo.setPageMargins(QMarginsF(m, m, m, m), QPageLayout.Unit.Millimeter)


def guardar_recibo_pdf(htmls: list[str], ruta: Path) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    escritor = QPdfWriter(str(ruta))
    escritor.setResolution(RESOLUCION)
    escritor.setTitle(ruta.stem)
    _pagina_carta(escritor)
    _pintar_en(escritor, htmls)
    return ruta


def imprimir_recibo(padre: QWidget | None, htmls: list[str]) -> bool:
    """Abre el diálogo de impresión de Windows. Devuelve False si la persona canceló."""
    impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
    _pagina_carta(impresora)
    dialogo = QPrintDialog(impresora, padre)
    dialogo.setWindowTitle("Imprimir recibo")
    if dialogo.exec() != QPrintDialog.DialogCode.Accepted:
        return False
    _pintar_en(impresora, htmls)
    return True


def vista_recibo(htmls: list[str], ancho_px: int = 816) -> QImage:
    """La hoja carta completa como imagen, para verla en pantalla antes de imprimir."""
    pulgadas_ancho, pulgadas_alto = 8.5, 11
    escala = ancho_px / (pulgadas_ancho * RESOLUCION)
    imagen = QImage(ancho_px, round(pulgadas_alto * RESOLUCION * escala), QImage.Format.Format_RGB32)
    imagen.fill(QColor("white"))
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    pintor.scale(escala, escala)
    margen = MARGEN_RECIBO_MM / 25.4 * RESOLUCION
    pintor.translate(margen, margen)
    _pintar_mitades(pintor, pulgadas_ancho * RESOLUCION - 2 * margen, pulgadas_alto * RESOLUCION - 2 * margen, htmls)
    pintor.end()
    return imagen
