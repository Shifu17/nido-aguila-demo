r"""Crea una base de prueba con 10 jugadores para probar el programa a mano (no toca los datos del club).

Uso:
    .venv\Scripts\python herramientas\datos_prueba.py                 # en %LOCALAPPDATA%\NidoAguila-pruebas
    .venv\Scripts\python herramientas\datos_prueba.py <carpeta>
    .venv\Scripts\python herramientas\datos_prueba.py --abrir         # crea los datos y abre el programa con ellos

Para volver a abrir el programa con esos datos después (PowerShell):
    $env:NIDO_CARPETA = "$env:LOCALAPPDATA\NidoAguila-pruebas"; .venv\Scripts\python -m nido_aguila

Usuarios: oscar / secreta1 (administrador) y maria / cajera1 (cajero).
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CARPETA_REAL = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NidoAguila"
CARPETA_PRUEBAS = CARPETA_REAL.with_name("NidoAguila-pruebas")

# (tutor, teléfono, aviso firmado, [(jugador, nacimiento, femenil)])
FAMILIAS = [
    ("Ana López Ramírez", "8441234567", True,
     [("Luis López Ramírez", date(2015, 3, 4), False), ("Sofía López Ramírez", date(2013, 8, 20), False),
      ("Valeria López Ramírez", date(2011, 1, 9), True)]),
    ("José Peña Torres", "8180001234", True,
     [("Mateo Peña Ortiz", date(2015, 11, 2), False), ("Diego Peña Ortiz", date(2017, 6, 15), False)]),
    ("Marta Cruz Vega", "8445550101", True, [("Emiliano Cruz Vega", date(2012, 4, 30), False)]),
    ("Ricardo Garza Treviño", "8442223344", True, [("Santiago Garza Ruiz", date(2014, 9, 12), False)]),
    ("Laura Martínez Flores", "8449876543", False,
     [("Camila Hernández Martínez", date(2012, 2, 18), True), ("Iker Hernández Martínez", date(2016, 7, 3), False)]),
    ("Fernando Ríos Salinas", "8443332211", True, [("Leonardo Ríos Cantú", date(2013, 5, 27), False)]),
]


def crear(carpeta: Path) -> None:
    if (carpeta / "club.db").exists():
        sys.exit(f"Ya hay datos en {carpeta}. Borra esa carpeta o elige otra para crear datos nuevos.")
    if carpeta.resolve() == CARPETA_REAL.resolve():
        sys.exit("Esa es la carpeta de los datos del club: los datos de prueba van en otra.")
    os.environ["NIDO_CARPETA"] = str(carpeta)

    from nido_aguila.datos.conexion import abrir
    from nido_aguila.servicios import ajustes, cobros, ficha_medica, uniformes, usuarios
    from nido_aguila.servicios import cargos as cg
    from nido_aguila.servicios import inventario as inv
    from nido_aguila.servicios import jugadores as jug

    con = abrir()
    usuarios.crear_usuario(con, None, "oscar", "Oscar Elías", "admin", "secreta1")
    admin = usuarios.iniciar_sesion(con, "oscar", "secreta1")
    usuarios.crear_usuario(con, admin, "maria", "María López", "cajero", "cajera1")
    cajera = usuarios.iniciar_sesion(con, "maria", "cajera1")
    usuarios.generar_codigo_recuperacion(con, admin)   # así no pide anotar un código al entrar
    ajustes.guardar_general(con, admin, "Club Nido Águila", 10, 3, "Calle Laguna 245, Col. Las Águilas, Saltillo",
                            "844 410 2030")
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000), (3, 1500)])

    # Familias y jugadores, todos inscritos desde septiembre
    alta = date(2026, 9, 1)
    femenil = next(c.id for c in ajustes.listar_categorias(con) if c.nombre == "Femenil")
    tutores: dict[str, int] = {}
    ids: dict[str, int] = {}
    for tutor, telefono, firmado, hijos in FAMILIAS:
        tutores[tutor] = jug.guardar_tutor(con, admin, jug.Tutor(
            None, tutor, telefono, emergencia_nombre="Abuela", emergencia_parentesco="Abuela",
            emergencia_telefono="8440000000", consentimiento_fecha="2026-09-01" if firmado else None))
        for nombre, nacimiento, es_femenil in hijos:
            ids[nombre] = jug.inscribir_jugador(con, admin, tutores[tutor], nombre, nacimiento,
                                                femenil if es_femenil else None, fecha_alta=alta)

    cg.asignar_beca(con, admin, ids["Leonardo Ríos Cantú"], 5000, "Buen promedio escolar", "2026-09")
    ficha_medica.guardar_ficha(con, admin, ids["Luis López Ramírez"], ficha_medica.Ficha(
        "O+", "Penicilina", "Asma leve", "Salbutamol en crisis", "IMSS", "", "2026-01-10", "2027-01-10"))
    ficha_medica.guardar_ficha(con, admin, ids["Mateo Peña Ortiz"], ficha_medica.Ficha(
        "A+", "", "", "", "ISSSTE", "", "2025-11-01", "2026-11-01"))

    # Mensualidades de septiembre a este mes
    periodo = "2026-09"
    while periodo <= cg.periodo_de(date.today()):
        cg.generar(con, admin, "mensualidad", periodo)
        periodo = cg.sumar_meses(periodo, 1)

    def pagar(tutor: str, cuantos: int | None, metodo: str = "efectivo", referencia: str = "",
              abono_final: int | None = None, por=admin) -> None:
        """Paga los `cuantos` adeudos más antiguos (None: todos); el último, solo `abono_final` centavos."""
        adeudos = cobros.adeudos_de_tutor(con, tutores[tutor])[:cuantos]
        abonos = {c.id: c.saldo for c in adeudos}
        if abono_final is not None:
            abonos[adeudos[-1].id] = abono_final
        cobros.cobrar(con, por, tutores[tutor], abonos, metodo, referencia)

    pagar("Ana López Ramírez", 6)                                         # sep y oct de los tres
    pagar("Ana López Ramírez", 3, abono_final=20000, por=cajera)          # nov: dos completos y un abono
    pagar("José Peña Torres", None, "transferencia", "SPEI 4471")         # al corriente
    pagar("Marta Cruz Vega", 1)                                           # debe oct, nov y dic
    pagar("Ricardo Garza Treviño", 3, por=cajera)                         # debe dic
    pagar("Fernando Ríos Salinas", 2, "deposito", "Folio 99812")          # debe nov y dic
    # Laura Martínez no ha pagado nada (y no ha firmado el aviso de privacidad)

    # Uniformes
    uniforme = cg.concepto_de_tipo(con, "uniforme")
    assert uniforme.id is not None
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(uniforme.id, "Uniforme de juego", "uniforme", 45000, False))
    for nombre, talla, playera in (("Luis López Ramírez", "10", "7"), ("Camila Hernández Martínez", "CH", "4"),
                                   ("Emiliano Cruz Vega", "14", "11")):
        uniformes.pedir(con, admin, ids[nombre], uniforme.id, talla, numero_playera=playera)
    emiliano = uniformes.pedidos(con, texto="emiliano")[0]
    cobros.cobrar(con, admin, emiliano.tutor_id, {emiliano.cargo.id: emiliano.saldo}, "efectivo")
    uniformes.entregar(con, admin, emiliano.id)

    # Utilería
    for nombre, minimo, hay, notas in (("Balones del 5", 15, 18, "Bodega 1"), ("Balones del 4", 10, 6, "Bodega 1"),
                                       ("Conos", 30, 40, ""), ("Petos", 24, 30, "Naranjas y verdes")):
        inv.guardar_articulo(con, admin, None, nombre, minimo, notas, hay)
    articulos = {x.nombre: x.id for x in inv.listar_articulos(con)}
    inv.prestar(con, admin, articulos["Balones del 5"], 6, "Profe Ramiro (2015)", date.today())
    inv.prestar(con, admin, articulos["Petos"], 12, "Profe Laura (Femenil)")
    con.close()

    print(f"Datos de prueba creados en {carpeta}")
    print(f"  {len(ids)} jugadores en {len(tutores)} familias, mensualidades de septiembre a hoy, cobros y adeudos.")
    print("  Usuarios: oscar / secreta1 (administrador) y maria / cajera1 (cajero).")


def main() -> None:
    argumentos = [a for a in sys.argv[1:] if a != "--abrir"]
    carpeta = Path(argumentos[0]).resolve() if argumentos else CARPETA_PRUEBAS
    crear(carpeta)
    if "--abrir" in sys.argv:
        entorno = dict(os.environ, NIDO_CARPETA=str(carpeta), NIDO_SIN_ACTUALIZAR="1")
        subprocess.Popen([sys.executable, "-m", "nido_aguila"], env=entorno,
                         cwd=Path(__file__).resolve().parents[1])
    else:
        print("Para abrir el programa con estos datos (PowerShell):")
        print(f'  $env:NIDO_CARPETA = "{carpeta}"; .venv\\Scripts\\python -m nido_aguila')


if __name__ == "__main__":
    main()
