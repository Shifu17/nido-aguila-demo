"""Documentos para imprimir: HTML → PDF tamaño carta y abrirlo con el visor de Windows."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import QDesktopServices, QPageLayout, QPageSize, QPdfWriter, QTextDocument

RESOLUCION = 96   # la misma con la que QTextDocument acomoda el texto: así 10 pt miden 10 pt


def guardar_pdf(html: str, ruta: Path, margen_mm: float = 15) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    escritor = QPdfWriter(str(ruta))
    escritor.setResolution(RESOLUCION)
    escritor.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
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
