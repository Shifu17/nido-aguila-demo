"""Actualizador: comparar versiones, leer el Release de GitHub y descargar con huella SHA-256 (sin internet)."""
import hashlib
import io
import json

import pytest

from nido_aguila.servicios import actualizador as a

INSTALADOR = b"MZ" + b"instalador de prueba" * 1000
BASE = a.DESCARGAS + "v1.1.0/"


def release(version="1.1.0", activos=True, base=BASE, **extra) -> dict:
    datos = {"tag_name": f"v{version}", "body": "Arreglos varios", "draft": False, "prerelease": False,
             "assets": []}
    if activos:
        nombre = a.nombre_instalador(version)
        datos["assets"] = [
            {"name": nombre, "browser_download_url": base + nombre, "size": len(INSTALADOR)},
            {"name": nombre + ".sha256", "browser_download_url": base + nombre + ".sha256", "size": 90}]
    datos.update(extra)
    return datos


class Red:
    """Responde según la dirección pedida; guarda los pedidos."""

    def __init__(self, respuestas: dict[str, bytes | Exception]):
        self.respuestas = respuestas
        self.pedidos: list = []

    def __call__(self, pedido):
        self.pedidos.append(pedido)
        valor = self.respuestas[pedido.full_url]
        if isinstance(valor, Exception):
            raise valor
        return io.BytesIO(valor)


@pytest.mark.parametrize("publicada, actual, nueva", [
    ("1.1.0", "1.0.0", True), ("1.0.0", "1.0.0", False), ("0.9.9", "1.0.0", False),
    ("1.0.10", "1.0.9", True), ("1.1", "1.0.5", True), ("1.0", "1.0.0", False), ("basura", "1.0.0", False)])
def test_comparar_versiones(publicada, actual, nueva):
    assert a.es_mas_nueva(publicada, actual) is nueva


def test_buscar_encuentra_la_nueva():
    red = Red({a.API: json.dumps(release()).encode()})
    n = a.buscar("1.0.0", red)
    assert n is not None and n.version == "1.1.0" and n.notas == "Arreglos varios"
    assert n.nombre_instalador == "NidoAguila-Setup-1.1.0.exe" and n.tamano == len(INSTALADOR)
    assert red.pedidos[0].get_header("User-agent").startswith("NidoAguila/")


@pytest.mark.parametrize("datos", [release("1.0.0"), release(activos=False), release(draft=True),
                                   release(prerelease=True)])
def test_buscar_sin_novedad(datos):
    assert a.buscar("1.0.0", Red({a.API: json.dumps(datos).encode()})) is None


def test_buscar_acepta_el_nombre_anterior_del_repositorio():
    """Las descargas pueden venir con el nombre que tuvo el repositorio (nido-aguila-demo)."""
    red = Red({a.API: json.dumps(release(base=a.DESCARGAS_ANTES + "v1.1.0/")).encode()})
    n = a.buscar("1.0.0", red)
    assert n is not None and n.url_instalador.startswith(a.DESCARGAS_ANTES)


def test_api_por_numero_de_repositorio():
    assert a.API.startswith("https://api.github.com/repositories/") and "nido-aguila" not in a.API


def test_buscar_rechaza_descargas_de_otro_lado():
    red = Red({a.API: json.dumps(release(base="https://ejemplo.com/")).encode()})
    with pytest.raises(a.ErrorActualizacion, match="no viene del repositorio"):
        a.buscar("1.0.0", red)


@pytest.mark.parametrize("respuesta", [OSError("sin red"), b"no es json", b"[]"])
def test_buscar_sin_internet_o_respuesta_rara(respuesta):
    with pytest.raises(a.ErrorActualizacion):
        a.buscar("1.0.0", Red({a.API: respuesta}))


def novedad() -> a.Novedad:
    n = a.buscar("1.0.0", Red({a.API: json.dumps(release()).encode()}))
    assert n is not None
    return n


def test_descargar_revisa_la_huella(tmp_path):
    n = novedad()
    huella = f"{hashlib.sha256(INSTALADOR).hexdigest()}  {n.nombre_instalador}\n".encode()
    avances: list[tuple[int, int]] = []
    ruta = a.descargar(n, tmp_path, lambda x, total: avances.append((x, total)),
                       Red({n.url_huella: huella, n.url_instalador: INSTALADOR}))
    assert ruta.read_bytes() == INSTALADOR and ruta.name == "NidoAguila-Setup-1.1.0.exe"
    assert avances[-1] == (len(INSTALADOR), len(INSTALADOR)) and not list(tmp_path.glob("*.part"))


def test_descarga_alterada_no_se_queda(tmp_path):
    n = novedad()
    huella = hashlib.sha256(b"otro archivo").hexdigest().encode()
    with pytest.raises(a.ErrorActualizacion, match="no coincide"):
        a.descargar(n, tmp_path, abrir_url=Red({n.url_huella: huella, n.url_instalador: INSTALADOR}))
    assert list(tmp_path.iterdir()) == []


def test_descarga_cortada_o_huella_mala(tmp_path):
    n = novedad()
    huella = hashlib.sha256(INSTALADOR).hexdigest().encode()
    with pytest.raises(a.ErrorActualizacion, match="Se cortó"):
        a.descargar(n, tmp_path, abrir_url=Red({n.url_huella: huella, n.url_instalador: OSError("corte")}))
    with pytest.raises(a.ErrorActualizacion, match="huella"):
        a.descargar(n, tmp_path, abrir_url=Red({n.url_huella: b"nada", n.url_instalador: INSTALADOR}))
    assert list(tmp_path.iterdir()) == []


def test_solo_https():
    with pytest.raises(a.ErrorActualizacion):
        a._pedido("http://github.com/x")


# --- Actualización sola: descarga en segundo plano e instalador pendiente ---------------

def test_descargar_si_hay_no_baja_dos_veces(tmp_path):
    n = novedad()
    huella = hashlib.sha256(INSTALADOR).hexdigest().encode()
    red = Red({a.API: json.dumps(release()).encode(), n.url_huella: huella, n.url_instalador: INSTALADOR})
    ruta = a.descargar_si_hay(tmp_path, "1.0.0", red)
    assert ruta is not None and ruta.read_bytes() == INSTALADOR
    red.pedidos.clear()
    assert a.descargar_si_hay(tmp_path, "1.0.0", red) == ruta
    assert [p.full_url for p in red.pedidos] == [a.API]          # solo preguntó la versión


def test_descargar_si_hay_sin_novedad(tmp_path):
    assert a.descargar_si_hay(tmp_path, "1.1.0", Red({a.API: json.dumps(release()).encode()})) is None
    assert list(tmp_path.iterdir()) == []


def test_pendiente_toma_el_mas_nuevo_y_limpia_los_viejos(tmp_path):
    assert a.pendiente(tmp_path / "no_existe", "1.0.0") is None
    for nombre in ("NidoAguila-Setup-1.0.0.exe", "NidoAguila-Setup-1.0.0.exe.intento", "NidoAguila-Setup-1.1.0.exe",
                   "NidoAguila-Setup-1.2.0.exe", "NidoAguila-Setup-1.3.0.exe.part", "otro.exe"):
        (tmp_path / nombre).write_bytes(b"x")
    assert a.pendiente(tmp_path, "1.0.0") == ("1.2.0", tmp_path / "NidoAguila-Setup-1.2.0.exe")
    assert not (tmp_path / "NidoAguila-Setup-1.0.0.exe").exists()
    assert not (tmp_path / "NidoAguila-Setup-1.0.0.exe.intento").exists()
    assert (tmp_path / "NidoAguila-Setup-1.3.0.exe.part").exists()     # descarga a medias: no cuenta
    assert a.pendiente(tmp_path, "1.2.0") is None


@pytest.mark.parametrize("abrir_despues, extra", [(True, []), (False, ["/ABRIR=no"])])
def test_instalar_silencioso(monkeypatch, tmp_path, abrir_despues, extra):
    abiertos: list[list[str]] = []
    monkeypatch.setattr(a.sys, "platform", "win32")
    monkeypatch.setattr(a.subprocess, "Popen", lambda args, **_k: abiertos.append(args))
    monkeypatch.setattr(a, "instalador_abierto", None)
    exe = tmp_path / "NidoAguila-Setup-1.1.0.exe"
    a.instalar(exe, abrir_despues)
    assert abiertos == [[str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", *extra]]
    assert a.instalador_abierto == exe
