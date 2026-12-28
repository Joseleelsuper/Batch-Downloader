"""Recalcula las tablas del apartado D.5 sobre los registros guardados. No accede a la red."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

from ensayo_local import DATOS
from medir_busqueda import MODOS, validar_consultas
from medir_descargas import FASES, filas_fuentes, ruta_lote


def exigir(condicion: bool, mensaje: str):
    if not condicion:
        raise ValueError(mensaje)


def leer(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8"))


def estadisticas(valores: list) -> dict:
    presentes = [x for x in valores if x is not None]
    return {"n": len(presentes), "observaciones": valores,
            "mediana": median(presentes) if presentes else None,
            "minimo": min(presentes, default=None), "maximo": max(presentes, default=None)}


def busqueda(raiz: Path) -> dict:
    plan = leer(raiz / "consultas.json")
    datos = leer(raiz / "busqueda.json")
    consultas = {c["id"]: c for c in plan["consultas"]}
    validar_consultas(plan)
    tipos = {"nombre": 10, "tarea": 10, "sinónimos": 10}
    if plan.get("bilingue"):
        tipos.update({"tarea": 20, "ambigua": 4, "sin_respuesta": 6})
        exigir(Counter(c["idioma"] for c in consultas.values() if c["tipo"] == "tarea")
               == {"es": 10, "en": 10}, "Faltan tareas en español o inglés")
    exigir(Counter(c["tipo"] for c in consultas.values()) == tipos, "Muestra de consultas incorrecta")
    exigir(plan["revision"] == datos["revision"] and plan["filtros"] == datos["filtros"]
           and plan["fijadoUTC"] < datos["inicioUTC"] and datos["antes"] == datos["despues"],
           "Cambió la revisión, el protocolo, el catálogo o el índice")
    estado = datos["antes"]
    indice = estado["indice"]
    exigir(indice["complete"] and indice["expected"] == indice["indexed"]
           == estado["catalogo"]["all"] > 0, "Cobertura incompleta")

    filas = datos["resultados"]
    claves = {(x["id"], x["solicitado"]) for x in filas}
    exigir(len(filas) == 2 * len(consultas) and claves == {(i, m) for i in consultas for m in MODOS},
           "Se necesitan dos respuestas por consulta")
    for x in filas:
        if "error" in x:
            exigir(x.get("posicion") is None, "Acierto sin respuesta")
            continue
        if x["aplicado"] == "semantic":
            exigir(x["indice"] == indice["indexVersion"] and x["modelo"] == estado["modelo"]["version"],
                   "Versión inesperada en la respuesta semántica")
        candidatos = x["cincoPrimeros"]
        exigir(x["http"] == 200 and len(set(candidatos)) == len(candidatos) == min(x["total"], 5)
               and x["aplicado"] in MODOS, "Página de resultados incorrecta")
        pertinentes = consultas[x["id"]]["pertinentes"]
        puesto = next((i for i, slug in enumerate(candidatos, 1) if slug in pertinentes), None)
        exigir(puesto == x["posicion"], "Primera posición incorrecta en " + x["id"])

    resumen = {}
    grupos = list(tipos) + ["total"]
    if plan.get("bilingue"):
        grupos.extend(["es", "en", "tarea_es", "tarea_en"])
    for tipo in grupos:
        grupo = []
        for x in filas:
            c = consultas[x["id"]]
            if c["tipo"] == tipo or (c["tipo"] != "sin_respuesta" and tipo in
                    ("total", c.get("idioma"), c["tipo"] + "_" + c.get("idioma", ""))):
                grupo.append(x)
        aciertos = {}
        resultados = {}
        for modo in MODOS:
            seleccion = [x for x in grupo if x["solicitado"] == modo]
            aciertos[modo] = {x["id"] for x in seleccion if x.get("posicion")}
            posiciones = [x["posicion"] for x in seleccion if x.get("posicion")]
            resultados[modo] = {
                "consultas": len(seleccion),
                "sinResultados": [x["id"] for x in seleccion if "error" not in x and x["total"] == 0],
                "errores": [x["id"] for x in seleccion if "error" in x],
                "respaldoLiteral": [x["id"] for x in seleccion if modo == "semantic"
                                    and x.get("aplicado") == "lexical"],
                "medianaMs": estadisticas([x["ms"] for x in seleccion if "error" not in x])["mediana"],
            }
            if tipo == "sin_respuesta":
                resultados[modo]["falsosPositivos"] = [x["id"] for x in seleccion
                                                      if "error" not in x and x["total"] > 0]
                continue
            resultados[modo].update(aciertos=len(posiciones),
                                    medianaPrimerAcierto=median(posiciones) if posiciones else None,
                                    sinAcierto=[x["id"] for x in seleccion if not x.get("posicion")])
            if plan.get("bilingue"):
                resultados[modo].update(top1=posiciones.count(1), top3=sum(p <= 3 for p in posiciones),
                                        mrr5=sum(1 / p for p in posiciones) / len(seleccion))
        if tipo == "sin_respuesta":
            resumen[tipo] = resultados
            continue
        literal, semantico = [aciertos[modo] for modo in MODOS]
        resultados["parejas"] = {
            "ambos": len(literal & semantico), "soloLiteral": len(literal - semantico),
            "soloSemantico": len(semantico - literal),
            "ninguno": len(grupo) // 2 - len(literal | semantico),
        }
        resumen[tipo] = resultados
    return resumen


def descargas(raiz: Path) -> dict:
    plan = leer(raiz / "muestra.json")
    muestra = [a["appId"] for g in plan["lotes"] for a in g]
    exigir([len(g) for g in plan["lotes"]] == [1, 5, 10] and len(set(muestra)) == 16
           and plan["repeticiones"] == 3, "Muestra de descargas incorrecta")
    huella = hashlib.sha256(filas_fuentes(plan["lotes"]).encode("utf-8")).hexdigest()
    por_lote = {}
    por_app = Counter()
    estados = Counter()
    inicios = set()
    for grupo in plan["lotes"]:
        n = len(grupo)
        esperado = {(a["slug"], a["appId"], a["sourceRef"]) for a in grupo}
        trabajos = []
        for ronda in (1, 2, 3):
            t = leer(ruta_lote(raiz / "descargas", ronda, n))
            exigir((t["revision"], t["lote"], t["ronda"]) == (plan["revision"], n, ronda)
                   and plan["fijadoUTC"] < t["inicioUTC"] and t["inicioUTC"] not in inicios,
                   "Revisión, ronda o fecha incorrecta")
            exigir(t["huellaFuentes"] == huella, "Metadatos iniciales distintos a los de la muestra")
            inicios.add(t["inicioUTC"])
            items = t["elementos"]
            exigir(len(items) == n and esperado == {(x["slug"], x["appId"], x["sourceRef"])
                   for x in items}, "Se ha cambiado alguna fuente")
            for x in items:
                if x["verificado"]:
                    exigir("zip" in t and not x["manual"] and x["estado"] == "COMPLETED"
                           and x["bytes"] > 0 and len(x["sha256"]) == 64,
                           "Instalador sin evidencia de verificación")
                por_app[x["slug"]] += int(x["verificado"])
                estados["verificado" if x["verificado"] else "manual" if x["manual"]
                        else x.get("error") or t.get("error") or "sin_verificar"] += 1
            trabajos.append(t)

        tiempos = {k: estadisticas([t["s"][k] for t in trabajos])
                   for k in ("aceptacion", "preparacion", "cliente", "total")}
        tiempos.update({k: estadisticas([t["fases"][k]["s"] for t in trabajos]) for k in FASES})
        por_lote[n] = {
            "estados": [t["estado"] for t in trabajos],
            "verificados": [sum(x["verificado"] for x in t["elementos"]) for t in trabajos],
            "segundos": tiempos,
        }
    return {"intentos": sum(estados.values()), "resultados": estados,
            "aplicaciones": por_app, "tresDeTres": sum(x == 3 for x in por_app.values()),
            "lotes": por_lote}


def plataformas(raiz: Path) -> dict:
    plan = leer(raiz / "muestra.json")
    resolucion = leer(raiz / "resolucion.json")
    entrega = leer(raiz / "entrega.json")
    for datos in (resolucion, entrega):
        exigir(plan["revision"] == datos["revision"] and plan["fijadoUTC"] < datos["inicioUTC"]
               < datos["finUTC"], "Revisión o cronología incorrecta")
    fichas, fuentes = plan["fichas"], plan["fuentes"]
    exigir(len({x["appId"] for x in fichas}) == len(fichas) == 16, "Fichas incorrectas")
    exigir(len({x["sourceRef"] for x in fuentes}) == len(fuentes) == 27 and
           entrega["huellaFuentes"] == hashlib.sha256(filas_fuentes([fuentes]).encode()).hexdigest(),
           "Fuentes incorrectas")
    sistemas = ("windows", "linux", "macos")
    filas = resolucion["resultados"]
    for ficha, r in zip(fichas, filas, strict=True):
        exigir(ficha.items() <= r.items() and r["s"] >= 0, "Resolución ajena a la muestra")
        if "error" not in r:
            exigir(sum(r["sistemas"].values()) == r["trazas"]["publication"]["publishable"]
                   == sum(r["vias"].values()), "Conteos de publicación incoherentes")
    resumen = {"resolucion": {}, "entrega": {}}
    for clave in ["total", *sorted({x["estrategia"] for x in fichas})]:
        grupo = [x for x in filas if clave in ("total", x["estrategia"])]
        motivos = Counter()
        for r in grupo:
            if "error" in r:
                motivos[r["error"]] += 1
                continue
            for via in ("direct", "fallback"):
                for campo in ("errors", "rejected"):
                    motivos.update(r["trazas"][via][campo])
        resumen["resolucion"][clave] = {
            "n": len(grupo), "conBinario": sum(bool(r["sistemas"]) for r in grupo),
            "porSistema": {so: sum(so in r["sistemas"] for r in grupo) for so in sistemas},
            "medianaS": median(x["s"] for x in grupo), "incidencias": motivos,
        }
    intentos = []
    for fuente, t in zip(fuentes, entrega["resultados"], strict=True):
        x, = t["elementos"]
        exigir(all(x[k] == fuente[k] for k in ("appId", "slug", "sourceRef", "sistema")),
               "Entrega ajena a la muestra")
        if x["verificado"] or x["manual"]:
            exigir("zip" in t and x["verificado"] != x["manual"] and t["zip"]["bytes"] > 0
                   and len(t["zip"]["sha256"]) == 64, "Falta acreditar el ZIP")
        if x["verificado"]:
            exigir(x["estado"] == "COMPLETED" and x["bytes"] > 0 and len(x["sha256"]) == 64
                   and (x["sistema"] != "linux" or x.get("receta")), "Binario sin verificar")
        motivo = (t.get("errorVerificacion") or t.get("errorEntrega") or x.get("error") or t.get("error"))
        estado = "binario" if x["verificado"] else "manual" if x["manual"] else "fallo"
        intentos.append((fuente, estado, motivo, t.get("s", {}).get("total"), x.get("receta")))
    for so in sistemas:
        muestra = [i for i in intentos if i[0]["sistema"] == so]
        exigir(len(muestra) == 9, "Tamaño por plataforma incorrecto")
        por_via = {}
        for clave in ["total", *sorted({i[0]["estrategia"] for i in muestra})]:
            grupo = [i for i in muestra if clave in ("total", i[0]["estrategia"])]
            por_via[clave] = {"n": len(grupo), "estados": Counter(i[1] for i in grupo),
                              "motivos": Counter(i[2] for i in grupo if i[2]),
                              "recetas": Counter(i[4] for i in grupo if i[4]),
                              "segundosHastaZip": estadisticas([i[3] for i in grupo])}
        resumen["entrega"][so] = por_via
    return resumen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=DATOS, help="Carpeta con los registros del ensayo")
    args = parser.parse_args()
    comparar = plataformas if leer(args.datos / "consultas.json").get("bilingue") else descargas
    print(json.dumps({"busqueda": busqueda(args.datos), "descargas": comparar(args.datos)},
                     ensure_ascii=False, indent=2, allow_nan=False))
