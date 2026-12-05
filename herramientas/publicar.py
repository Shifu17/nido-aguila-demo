r"""Publica el instalador en GitHub Releases (de ahí lo descargan el club y el actualizador).

Uso:  .venv\Scripts\python herramientas\publicar.py "Qué cambió en esta versión"

Antes: herramientas\construir.py, todo en git (commit y push) y `gh auth login` una vez.
Crea la etiqueta v<versión> sobre el commit actual y sube el instalador y su .sha256.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from construir import RAIZ, version  # noqa: E402


def gh() -> str:
    encontrado = shutil.which("gh")
    if encontrado:
        return encontrado
    por_defecto = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GitHub CLI" / "gh.exe"
    if por_defecto.is_file():
        return str(por_defecto)
    sys.exit("No encontré GitHub CLI (gh). Instálalo con: winget install GitHub.cli")


def salida(*args: str) -> str:
    return subprocess.run(args, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def main() -> None:
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        sys.exit('Escribe qué cambió: publicar.py "Reportes en Excel y PDF; respaldos a USB"')
    v, cli = version(), gh()
    instalador = RAIZ / "dist" / f"NidoAguila-Setup-{v}.exe"
    huella = instalador.with_name(instalador.name + ".sha256")
    if not (instalador.is_file() and huella.is_file()):
        sys.exit(f"No está {instalador.name}: corre primero herramientas\\construir.py")
    if subprocess.run([cli, "auth", "status"], capture_output=True).returncode != 0:
        sys.exit("GitHub CLI no tiene sesión: corre `gh auth login` una vez.")
    if salida("git", "status", "--porcelain"):
        sys.exit("Hay cambios sin commit: guarda todo en git antes de publicar.")
    salida("git", "fetch", "-q", "origin")
    if salida("git", "rev-parse", "HEAD") != salida("git", "rev-parse", "origin/main"):
        sys.exit("El commit actual no está en origin/main: haz push antes de publicar.")
    etiqueta = f"v{v}"
    if subprocess.run([cli, "release", "view", etiqueta], cwd=RAIZ, capture_output=True).returncode == 0:
        sys.exit(f"Ya existe el Release {etiqueta}: sube la versión en nido_aguila/__init__.py.")
    notas = (f"{sys.argv[1].strip()}\n\n**Para instalar:** descarga `{instalador.name}` y ábrelo. "
             "Si ya tienes Nido Águila, el programa avisa solo de esta versión al abrirlo.\n\n"
             "Windows puede mostrar «Windows protegió su PC» porque el instalador no está firmado: "
             "«Más información» → «Ejecutar de todas formas».")
    r = subprocess.run([cli, "release", "create", etiqueta, str(instalador), str(huella), "--target", "main",
                        "--title", f"Nido Águila {v}", "--notes", notas, "--latest"], cwd=RAIZ)
    if r.returncode != 0:
        sys.exit("No se pudo publicar.")
    print(f"Publicado: https://github.com/Shifu17/nido-aguila-demo/releases/tag/{etiqueta}")


if __name__ == "__main__":
    main()
