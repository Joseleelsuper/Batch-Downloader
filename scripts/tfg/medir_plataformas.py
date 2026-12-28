"""Mide la resolución de fichas o la entrega de fuentes previamente seleccionadas."""
import argparse
import json
from pathlib import Path
from urllib.error import HTTPError

from ensayo_local import Servicio, ahora, compose, comprobar_revision, guardar
from medir_descargas import comprobar_fuentes, medir


def resolver(proyecto, fichas):
    codigo = Path(__file__).with_name("medir_resolucion.py").read_text(encoding="utf-8")
    salida = compose(proyecto, "exec", "-T", "scraper-api", "python", "-c", codigo,
                     json.dumps(fichas))
    filas = [json.loads(x.removeprefix("TFG_RESULTADO ")) for x in salida.splitlines()
             if x.startswith("TFG_RESULTADO ")]
    if [x["appId"] for x in filas] != [x["appId"] for x in fichas]:
        raise ValueError("Resolución incompleta")
    return filas


def entregar(proyecto, fuentes, registro):
    registro["huellaFuentes"] = comprobar_fuentes(proyecto, [fuentes])
    worker = Servicio(proyecto, "download-worker", 8080)
    sesiones = {so: Servicio(proyecto) for so in ("windows", "linux", "macos")}
    for x in fuentes:
        peticion = {"appIds": [x["appId"]], "operatingSystems": [x["sistema"]],
                    "sourceRef": x["sourceRef"]}
        inicio = ahora()
        try:
            fila = medir(sesiones[x["sistema"]], worker, [x], peticion)
        except OSError as exc:
            error = f"HTTP_{exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            fila = dict(inicioUTC=inicio, finUTC=ahora(), error=error, estado="INTERRUMPIDO",
                        elementos=[dict(x, manual=False, verificado=False)])
        registro["resultados"].append(fila)
        print(x["sistema"], x["slug"], fila["estado"], fila.get("errorVerificacion", ""), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proyecto")
    parser.add_argument("fase", choices=["resolucion", "entrega"])
    parser.add_argument("datos", type=Path, help="Carpeta con muestra.json")
    parser.add_argument("salida", type=Path, help="Fichero nuevo")
    args = parser.parse_args()
    plan = json.loads((args.datos / "muestra.json").read_text(encoding="utf-8"))
    comprobar_revision(plan["revision"])
    if args.salida.exists() or plan["fijadoUTC"] >= ahora():
        raise SystemExit("Revisa la fecha de la muestra y el destino del registro.")
    datos = dict(revision=plan["revision"], inicioUTC=ahora(), resultados=[])
    if args.fase == "resolucion":
        datos["resultados"] = resolver(args.proyecto, plan["fichas"])
    else:
        entregar(args.proyecto, plan["fuentes"], datos)
    datos["finUTC"] = ahora()
    guardar(args.salida, datos)


if __name__ == "__main__":
    main()
