"""Acceso a la copia aislada de Batch Downloader para los ensayos del apartado D.5."""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

DATOS = Path(__file__).resolve().parents[3] / "Batch-Downloader-Memoria" / "data" / "ensayo_2026_12"


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def comprobar_revision(esperada: str) -> None:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if revision != esperada or subprocess.call(["git", "diff", "--quiet", "HEAD", "--"]):
        raise SystemExit("Ejecuta el ensayo desde una copia limpia de la revisión de la muestra.")


def compose(proyecto: str, *args: str) -> str:
    if not proyecto.startswith(("bdtfg-", "tfg-")):
        raise SystemExit("Usa un proyecto Compose de ensayo aislado con prefijo tfg- o bdtfg-.")
    return subprocess.check_output(
        ["docker", "compose", "-p", proyecto, *args], text=True, encoding="utf-8"
    ).strip()


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Servicio:
    """Restringe el cliente a un puerto local y mantiene las cookies en memoria."""

    def __init__(self, proyecto: str, servicio: str = "webapp", puerto: int = 80):
        destino = compose(proyecto, "port", servicio, str(puerto))
        if not re.fullmatch(r"127\.0\.0\.1:\d+", destino):
            raise SystemExit(f"El puerto de {servicio} no está publicado en la interfaz local.")
        self.base = "http://" + destino
        self.cliente = build_opener(ProxyHandler({}), SinRedirecciones(), HTTPCookieProcessor())
        self.csrf = ""

    def abrir(self, ruta: str, datos: dict | None = None, tiempo: float = 30):
        cabeceras = {"Accept": "application/json"}
        cuerpo = None
        if datos is not None:
            if not self.csrf:
                self.csrf = self.leer("/api/v1/auth/csrf")["token"]
            cabeceras.update({"Content-Type": "application/json", "X-XSRF-TOKEN": self.csrf})
            cuerpo = json.dumps(datos).encode("utf-8")
        elif ruta.endswith(("/file", "/prometheus")):
            cabeceras["Accept"] = "*/*"
        solicitud = Request(self.base + ruta, data=cuerpo, headers=cabeceras)
        return self.cliente.open(solicitud, timeout=tiempo)

    def leer(self, ruta: str, datos: dict | None = None):
        with self.abrir(ruta, datos) as respuesta:
            return json.loads(respuesta.read() or "null")


def guardar(destino: Path, datos: dict) -> None:
    with destino.open("x", encoding="utf-8", newline="\n") as salida:
        json.dump(datos, salida, indent=2, ensure_ascii=False, allow_nan=False)
        salida.write("\n")
