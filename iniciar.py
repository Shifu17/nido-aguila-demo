"""Punto de entrada para PyInstaller y para abrir el programa desde el código."""
import sys

from nido_aguila.main import main

if __name__ == "__main__":
    sys.exit(main())
