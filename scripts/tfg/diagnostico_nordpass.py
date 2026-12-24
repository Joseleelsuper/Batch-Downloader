"""Explica la selección de NordPass después del ensayo, sin cambiar el índice ni sus ajustes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ensayo_local import DATOS, Servicio, ahora, comprobar_revision, guardar
from medir_busqueda import ejemplo_nordpass, estado


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proyecto", help="Mismo entorno aislado utilizado en medir_busqueda.py")
    parser.add_argument("resultados", type=Path, help="Fichero busqueda.json del ensayo terminado")
    parser.add_argument("--datos", type=Path, default=DATOS, help="Carpeta con consultas.json")
    args = parser.parse_args()
    destino = args.resultados.with_name("nordpass.json")
    if destino.exists():
        raise SystemExit("Ya existe el diagnóstico.")
    ensayo = json.loads(args.resultados.read_text(encoding="utf-8"))
    protocolo = json.loads((args.datos / "consultas.json").read_text(encoding="utf-8"))
    comprobar_revision(protocolo["revision"])
    web = Servicio(args.proyecto)
    motor = Servicio(args.proyecto, "semantic-service", 8000)
    inicio = estado(web, motor, args.proyecto)
    if ensayo["revision"] != protocolo["revision"] or ensayo["despues"] != inicio:
        raise SystemExit("El entorno ya no coincide con el que produjo los resultados.")

    datos = {"revision": ensayo["revision"], "inicioUTC": ahora(), "umbral": inicio["umbral"],
             "huellaDocumentos": inicio["huellaDocumentos"], "resultados": []}
    for consulta in protocolo["consultas"]:
        if consulta["id"] not in {"N01", "T01", "S01"}:
            continue
        # -1 incluye todas las direcciones posibles en la comparación coseno.
        # El argumento solo afecta a esta consulta de diagnóstico.
        normal = ejemplo_nordpass(web, args.proyecto, consulta)
        todos = ejemplo_nordpass(web, args.proyecto, consulta, minimo=-1)
        if any(x["modelo"] != inicio["modelo"]["version"]
               or x["indice"] != inicio["indice"]["indexVersion"] or x["truncado"]
               for x in (normal, todos)):
            raise SystemExit("Índice distinto o resultados truncados.")
        if todos["candidatos"] != inicio["indice"]["indexed"] or todos["similitud"] is None:
            raise SystemExit("No se pudo localizar la ficha en el índice completo.")
        if (normal["posicion"] is not None) != (todos["similitud"] >= inicio["umbral"]):
            raise SystemExit("El resultado difiere del criterio de similitud.")
        datos["resultados"].append({"configurado": normal, "minimoMenosUno": todos})
    if estado(web, motor, args.proyecto) != inicio:
        raise SystemExit("El catálogo o el índice cambiaron durante el diagnóstico.")
    datos["finUTC"] = ahora()
    guardar(destino, datos)


if __name__ == "__main__":
    main()
