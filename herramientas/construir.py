r"""Arma el instalador: pruebas → PyInstaller (carpeta) → Inno Setup → huella SHA-256.

Uso:  .venv\Scripts\python herramientas\construir.py [--sin-pruebas]

Deja en dist\:  NidoAguila-Setup-<versión>.exe  y  NidoAguila-Setup-<versión>.exe.sha256
(los dos se suben al Release de GitHub con herramientas\publicar.py).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PYTHON = RAIZ / ".venv" / "Scripts" / "python.exe"


def version() -> str:
    texto = (RAIZ / "nido_aguila" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__ = "([\d.]+)"', texto)
    if not m:
        sys.exit("No encontré __version__ en nido_aguila/__init__.py")
    return m.group(1)


def iscc() -> Path:
    candidatos = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                  Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe"]
    for c in candidatos:
        if c.is_file():
            return c
    sys.exit("No encontré Inno Setup 6 (ISCC.exe). Instálalo con: winget install JRSoftware.InnoSetup")


def correr(*args: str | Path, log: Path | None = None) -> None:
    print("»", " ".join(str(a) for a in args[:4]), "…" if len(args) > 4 else "")
    if log is None:
        r = subprocess.run([str(a) for a in args], cwd=RAIZ)
    else:
        with open(log, "w", encoding="utf-8") as f:
            r = subprocess.run([str(a) for a in args], cwd=RAIZ, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        sys.exit(f"Falló (código {r.returncode})" + (f"; revisa {log}" if log else ""))


def main() -> None:
    v = version()
    trabajo = RAIZ / "build" / "instalador"
    programa = trabajo / "dist" / "NidoAguila"
    dist = RAIZ / "dist"
    if "--sin-pruebas" not in sys.argv:
        correr(PYTHON, "-m", "pytest", "-q", "-o", "addopts=")
    shutil.rmtree(trabajo, ignore_errors=True)
    trabajo.mkdir(parents=True)
    recursos = RAIZ / "nido_aguila" / "recursos"
    correr(PYTHON, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed", "--name", "NidoAguila",
           "--icon", recursos / "icono.ico", "--add-data", f"{recursos};nido_aguila/recursos",
           "--distpath", trabajo / "dist", "--workpath", trabajo / "work", "--specpath", trabajo,
           RAIZ / "iniciar.py", log=trabajo / "pyinstaller.log")
    if not (programa / "NidoAguila.exe").is_file():
        sys.exit("PyInstaller no dejó NidoAguila.exe")
    dist.mkdir(exist_ok=True)
    correr(iscc(), f"/DVersion={v}", f"/DOrigen={programa}", f"/O{dist}", "/Q",
           RAIZ / "instalador" / "nido_aguila.iss", log=trabajo / "inno.log")
    instalador = dist / f"NidoAguila-Setup-{v}.exe"
    huella = hashlib.sha256(instalador.read_bytes()).hexdigest()
    (dist / f"{instalador.name}.sha256").write_text(f"{huella}  {instalador.name}\n", encoding="ascii")
    print(f"\nListo: {instalador} ({instalador.stat().st_size / 1024 / 1024:.1f} MB)\nSHA-256: {huella}")


if __name__ == "__main__":
    main()
