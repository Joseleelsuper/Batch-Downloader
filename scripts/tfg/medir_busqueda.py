"""Compara dos modos en el mismo catálogo, sin mezclar calentamiento y evaluación."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlencode

from ensayo_local import DATOS, Servicio, ahora, compose, comprobar_revision, guardar

MODOS = ("lexical", "semantic")
CONTROL = "diseñar diagramas de flujo"


def validar_consultas(plan: dict) -> None:
    consultas = plan["consultas"]
    textos = {x["consulta"].strip().casefold() for x in consultas}
    n = 50 if plan.get("bilingue") else 30
    if (len(consultas) != n or len(textos) != n or "" in textos or CONTROL.casefold() in textos
            or len({x["id"] for x in consultas}) != n):
        raise ValueError(f"Se requieren {n} identificadores y textos distintos del control.")
    for c in consultas:
        if (bool(c["pertinentes"]) == (c["tipo"] == "sin_respuesta")
                or c["tipo"] == "ambigua" and len(set(c["pertinentes"])) < 2):
            raise ValueError("Juicio de pertinencia incorrecto en " + c["id"])


def estado(web: Servicio, motor: Servicio, proyecto: str) -> dict:
    salud = motor.leer("/semantic/health")
    catalogo = web.leer("/api/v1/apps/stats")
    indice = salud["index"]
    if not (salud["searchReady"] and indice["complete"]
            and indice["expected"] == indice["indexed"] == catalogo["total"] > 0):
        raise SystemExit("El índice de la copia de prueba todavía no cubre el catálogo.")
    # El endpoint de salud no publica el umbral. Se lee del registro activo.
    umbral = compose(
        proyecto, "exec", "-T", "postgres", "sh", "-c",
        'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc '
        '"SELECT minimum_similarity FROM embedding_models WHERE active"',
    )
    huella = compose(
        proyecto, "exec", "-T", "postgres", "sh", "-c",
        """psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "
        SELECT encode(sha256(convert_to(string_agg(app_id::text||':'||content_hash,','
            ORDER BY app_id),'UTF8')),'hex') FROM semantic_documents WHERE active" """,
    )
    return {"catalogo": catalogo["filters"], "modelo": salud["model"], "indice": indice,
            "umbral": float(umbral), "huellaDocumentos": huella}


def buscar(web: Servicio, consulta: dict, filtros: dict, modo: str) -> dict:
    parametros = urlencode({"query": consulta["consulta"], **filtros, "searchMode": modo})
    fila = {"id": consulta["id"], "solicitado": modo, "inicioUTC": ahora()}
    inicio = perf_counter()
    try:
        with web.abrir("/api/v1/apps?" + parametros) as respuesta:
            cuerpo = respuesta.read()
            fila["http"] = respuesta.status
        fila["ms"] = round((perf_counter() - inicio) * 1000, 3)
        datos = json.loads(cuerpo)
        if (datos["requestedMode"] != modo or datos["page"] != 1
                or datos["pageSize"] != 5 or len(datos["data"]) != min(datos["total"], 5)):
            raise ValueError("respuesta_incoherente")
        slugs = [app["slug"] for app in datos["data"]]
        fila.update(aplicado=datos["appliedMode"], motivo=datos.get("degradedReason"),
                    modelo=datos.get("modelVersion"), indice=datos.get("indexVersion"),
                    total=datos["total"], cincoPrimeros=slugs)
        if "pertinentes" in consulta:
            fila["posicion"] = next((i for i, slug in enumerate(slugs, 1)
                                     if slug in consulta["pertinentes"]), None)
    except (OSError, KeyError, TypeError, ValueError) as error:
        fila["ms"] = round((perf_counter() - inicio) * 1000, 3)
        fila["error"] = type(error).__name__
        if isinstance(error, HTTPError):
            fila["http"] = error.code
    return fila


def ejemplo_nordpass(
    web: Servicio, proyecto: str, consulta: dict, minimo: float | None = None,
) -> dict:
    """Lectura didáctica posterior. El token del servicio permanece en su contenedor."""
    ficha = web.leer("/api/v1/apps/nordsecurity-nordpass")
    resumen = compose(proyecto, "exec", "-T", "semantic-service", "python", "-c", """
import json, os, sys
from urllib.request import build_opener, ProxyHandler, Request

texto, identificador, minimo = sys.argv[1:]
parametros = {"query": texto}
if minimo:
    parametros["minimumSimilarity"] = float(minimo)
peticion = Request("http://127.0.0.1:8000/internal/v1/semantic/search",
    data=json.dumps(parametros).encode(),
    headers={"Content-Type": "application/json",
             "X-Internal-Service-Token": os.environ["SEMANTIC_INTERNAL_SERVICE_TOKEN"]})
with build_opener(ProxyHandler({})).open(peticion, timeout=15) as respuesta:
    datos = json.load(respuesta)
candidatos = datos["candidates"]
ficha = next((x for x in candidatos if x["appId"] == identificador), {})
print(json.dumps({"similitud": ficha.get("similarity"), "posicion": ficha.get("rank"),
                  "candidatos": len(candidatos), "truncado": datos["truncated"],
                  "modelo": datos["modelVersion"], "indice": datos["indexVersion"]}))
""", consulta["consulta"], ficha["id"], "" if minimo is None else str(minimo))
    return {"id": consulta["id"], "slug": ficha["slug"], **json.loads(resumen)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proyecto", help="Proyecto Compose de prueba con el índice completo")
    parser.add_argument("salida", type=Path, help="Fichero JSON nuevo")
    parser.add_argument("--datos", type=Path, default=DATOS, help="Carpeta con consultas.json")
    args = parser.parse_args()
    if args.salida.exists():
        raise SystemExit("Ya existe el fichero de resultados.")
    protocolo = json.loads((args.datos / "consultas.json").read_text(encoding="utf-8"))
    comprobar_revision(protocolo["revision"])
    consultas, filtros = protocolo["consultas"], protocolo["filtros"]
    validar_consultas(protocolo)

    web = Servicio(args.proyecto)
    motor = Servicio(args.proyecto, "semantic-service", 8000)
    datos = {"revision": protocolo["revision"], "inicioUTC": ahora(), "filtros": filtros,
             "antes": estado(web, motor, args.proyecto), "consultaControl": CONTROL,
             "control": [], "resultados": []}
    # La repetición inmediata permite observar por separado una posible reutilización.
    for modo in MODOS:
        for nombre in ("calentamiento", "repeticion"):
            control = {"id": nombre, "consulta": CONTROL}
            datos["control"].append(buscar(web, control, filtros, modo))

    for numero, consulta in enumerate(consultas):
        for modo in (MODOS if numero % 2 == 0 else MODOS[::-1]):
            fila = buscar(web, consulta, filtros, modo)
            datos["resultados"].append(fila)
            print(fila["id"], modo, fila.get("aplicado"), fila.get("posicion"),
                  fila.get("error", ""), flush=True)
    datos["finUTC"] = ahora()
    datos["despues"] = estado(web, motor, args.proyecto)
    # El diagnóstico de diciembre queda fuera de las métricas.
    try:
        if not protocolo.get("bilingue"):
            ejemplo = next(c for c in consultas if c["id"] == "S01")
            datos["ejemploPosterior"] = ejemplo_nordpass(web, args.proyecto, ejemplo)
    finally:
        guardar(args.salida, datos)
    if datos["antes"] != datos["despues"]:
        raise SystemExit("Cambió el catálogo, el índice o el modelo durante la comparación.")


if __name__ == "__main__":
    main()
