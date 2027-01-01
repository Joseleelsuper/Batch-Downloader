"""Mide una ronda de tres lotes de Windows. Lee los ZIP sin extraer ni ejecutar archivos."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from time import perf_counter, sleep
from urllib.error import HTTPError
from uuid import UUID

from ensayo_local import DATOS, Servicio, ahora, compose, comprobar_revision, guardar

RUTA = "/api/v1/download-jobs"
CON_ARCHIVO = {"READY", "PARTIAL", "MANUAL_ONLY"}
TERMINALES = CON_ARCHIVO | {"FAILED", "CANCELLED", "EXPIRED"}
FASES = ("queue_wait", "resolution", "transfer", "packaging_wait", "packaging")
FORMATOS = {"windows": (".exe", ".msi"), "macos": (".dmg", ".pkg", ".zip"),
            "linux": (".deb", ".rpm", ".appimage", ".tar.gz", ".tar.xz", ".tar.bz2", ".zip")}
SERIE = re.compile(
    r'download_worker_(phase|queue_wait|packaging_wait)_seconds_(sum|count)'
    r'\{([^}]*)\}\s+([0-9.eE+-]+)'
)


def contadores(texto: str) -> dict:
    """Agrupa solo los temporizadores del trabajador y separa el resultado de cada operación."""
    valores = {}
    for serie, medida, etiquetas, valor in SERIE.findall(texto):
        tags = dict(re.findall(r'(\w+)="([^"]*)"', etiquetas))
        fase = tags["phase"] if serie == "phase" else serie
        clave = fase, tags.get("outcome", "total")
        valores.setdefault(clave, {})[medida] = float(valor)
    return valores


def medir_en_reposo(worker: Servicio) -> dict:
    for _ in range(60):
        with worker.abrir("/actuator/prometheus") as respuesta:
            texto = respuesta.read().decode("utf-8")
        activos = re.search(r'^download_worker_active_jobs\{[^}]*\}\s+(\S+)', texto, re.MULTILINE)
        if activos and float(activos[1]) == 0:
            return contadores(texto)
        sleep(0.25)
    raise RuntimeError("No se pudo aislar el tiempo de este trabajo.")


def diferencias(antes: dict, despues: dict) -> dict:
    if antes.keys() - despues.keys():
        raise ValueError("Desaparecieron series entre las dos lecturas del trabajador.")
    fases = {}
    for fase in FASES:
        resultados = {}
        for clave, nuevo in despues.items():
            if clave[0] != fase:
                continue
            previo = antes.get(clave, {"count": 0, "sum": 0})
            n = int(nuevo["count"] - previo["count"])
            segundos = round(nuevo["sum"] - previo["sum"], 9)
            if n < 0 or segundos < 0:
                raise ValueError("Se reiniciaron los temporizadores durante el ensayo.")
            if n:
                resultados[clave[1]] = {"n": n, "s": segundos}
        fases[fase] = {
            "n": sum(x["n"] for x in resultados.values()),
            "s": round(sum(x["s"] for x in resultados.values()), 9) if resultados else None,
            "resultados": resultados,
        }
    return fases


def resumen(fichero) -> tuple[int, str]:
    digest = hashlib.sha256()
    tamano = 0
    while bloque := fichero.read(1024 * 1024):
        tamano += len(bloque)
        digest.update(bloque)
    return tamano, digest.hexdigest()


def verificar_linux(z, usados: set, item: dict, ruta: str, trabajo: dict):
    """Contrasta la receta y las huellas del lote individual sin ejecutar el instalador."""
    recursos = Path(__file__).resolve().parents[2] / "services/download-worker/src/main/resources/linux-installer"
    usados.update(x for x in (recursos / "resources.list").read_text().splitlines() if x and not x.startswith("#"))
    componente = f"config/components/{item['appId']}.json"
    usados.update({componente, "config/bundle.json", "config/packages.conf", "checksums.sha256"})
    receta = json.loads(z.read(componente))
    if (json.loads(z.read("config/bundle.json"))["id"] != trabajo["id"]
            or receta["appId"] != item["appId"] or receta["sourceRef"] != item["sourceRef"]
            or receta["filename"] != ruta or receta["sizeBytes"] != item["bytes"]
            or receta["sha256"] != item["sha256"]):
        raise ValueError("componente_inconsistente")
    if "signatureFile" in receta:
        usados.add(f"signatures/{item['appId']}.asc")
        if receta["signatureFile"] not in usados or not receta["signatureFile"].startswith("signatures/"):
            raise ValueError("ruta_firma_invalida")
    pendientes = usados - {"checksums.sha256"}
    for linea in z.read("checksums.sha256").decode().splitlines():
        huella, _, nombre = linea.partition("  ")
        if nombre not in pendientes or hashlib.sha256(z.read(nombre)).hexdigest() != huella:
            raise ValueError("huella_linux_invalida")
        pendientes.remove(nombre)
    if pendientes:
        raise ValueError("faltan_huellas_linux")
    item["receta"] = receta["profile"]["strategy"]


def verificar(archivo, trabajo: dict, elementos: list[dict]) -> dict:
    """Comprueba el contenedor y enlaza cada entrada con la fuente elegida antes del ensayo."""
    archivo.seek(0)
    tamano, firma = resumen(archivo)
    if (tamano, firma) != (trabajo["artifactSizeBytes"], trabajo["artifactSha256"]):
        raise ValueError("zip_distinto_de_la_respuesta")
    with zipfile.ZipFile(archivo) as z:
        nombres = z.namelist()
        if len(set(nombres)) != len(nombres):
            raise ValueError("nombre_duplicado")
        manifiesto = json.loads(z.read("manifest.json"))
        if (manifiesto["manifestVersion"] != 3 or manifiesto["jobId"] != trabajo["id"]
                or manifiesto["status"] != trabajo["status"]):
            raise ValueError("manifiesto_inconsistente")
        entrada = {x["appId"]: x for x in manifiesto["items"]}
        api = {x["appId"]: x for x in trabajo["items"]}
        if (len(entrada) != len(manifiesto["items"]) or entrada.keys() != api.keys()
                or len(api) != trabajo["acceptedCount"]
                or not set(api) <= {x["appId"] for x in elementos}):
            raise ValueError("seleccion_inconsistente")
        usados = {"manifest.json"}
        for item in elementos:
            dato = entrada.get(item["appId"])
            if dato is None:
                continue
            detalle = api[item["appId"]]
            if dato["itemId"] != detalle["id"] or dato["sourceRef"] != item["sourceRef"]:
                raise ValueError("fuente_distinta")
            ruta = dato["archivePath"]
            if ruta:
                if ruta in usados or ruta not in nombres:
                    raise ValueError("ruta_inconsistente")
                usados.add(ruta)
            if dato["status"] != "COMPLETED":
                if ruta:
                    if dato.get("manualShortcut") != ruta or not ruta.lower().endswith(".url"):
                        raise ValueError("acceso_manual_invalido")
                    z.read(ruta)  # CRC, sin abrir la URL.
                    item["manual"] = True
                continue
            nombre = PurePosixPath(ruta)
            sistema = item.get("sistema", "windows")
            if (nombre.name != ruta or not ruta.lower().endswith(FORMATOS[sistema])
                    or dato["filename"] != ruta or dato.get("manualShortcut")):
                raise ValueError("entrada_invalida")
            with z.open(ruta) as binario:
                peso, huella = resumen(binario)  # zipfile comprueba también el CRC al llegar al final.
            if (peso <= 0 or peso != dato["sizeBytes"] or huella != dato["sha256"]
                    or detalle["status"] != "COMPLETED" or huella != detalle["sha256"]):
                raise ValueError("instalador_inconsistente")
            item.update(verificado=True, bytes=peso, sha256=huella, formato=nombre.suffix.lower())
            if sistema == "linux":
                verificar_linux(z, usados, item, ruta, trabajo)
        if set(nombres) != usados:
            raise ValueError("entradas_sin_declarar")
    return {"bytes": tamano, "sha256": firma, "versionManifiesto": 3}


def filas_fuentes(lotes: list[list[dict]]) -> str:
    campos = ("sourceRef", "appId", "slug", "sistema", "arquitectura", "archivo",
              "version", "bytesPrevistos", "vigenteHastaUTC")
    if "estrategia" in lotes[0][0]:
        campos += ("estrategia",)
    return "\n".join(sorted("\t".join(str(x[k]) for k in campos) for g in lotes for x in g))


def comprobar_fuentes(proyecto: str, lotes: list[list[dict]]) -> str:
    """Contrasta las referencias antes de cada ronda, sin extraer URL ni credenciales."""
    fichas = [x for g in lotes for x in g]
    ids = ",".join(f"UUID_TO_BIN('{UUID(x['sourceRef'])}')" for x in fichas)
    estrategia = ", r.metadata_json->>'$.candidate_source'" if "estrategia" in fichas[0] else ""
    consulta = f"""
        SELECT BIN_TO_UUID(r.id), BIN_TO_UUID(a.id), a.slug, d.operating_system, d.architecture,
               r.filename, r.version, r.size_bytes, r.expires_at{estrategia}
          FROM resolved_sources r
          JOIN download_sources d ON d.id = r.download_source_id
          JOIN software_apps a ON a.id = d.software_app_id
         WHERE r.id IN ({ids}) AND r.catalog_downloadable = 1 AND d.catalog_available = 1
               AND r.expires_at < UTC_TIMESTAMP() AND r.resolved_url_encrypted <> ''
               AND d.initial_url IS NOT NULL AND d.initial_url <> ''
         ORDER BY r.id"""
    resultado = compose(
        proyecto, "exec", "-T", "mysql", "sh", "-c",
        'MYSQL_PWD="$MYSQL_PASSWORD" mysql -NBr -u"$MYSQL_USER" -D "$MYSQL_DATABASE" -e "$1"',
        "comprobar", consulta,
    )
    if resultado != filas_fuentes(lotes):
        raise SystemExit("Las fuentes difieren del estado inicial. Revisa la copia de prueba.")
    return hashlib.sha256(resultado.encode("utf-8")).hexdigest()


def colecciones_ensayo(web: Servicio) -> dict[str, str]:
    """Localiza las colecciones oficiales de la muestra y conserva sus UUID para toda la ronda."""
    ids = {}
    pagina = 1
    while True:
        resultado = web.leer(f"/api/v1/bundles?type=official&pageSize=60&page={pagina}")
        ids.update({b["slug"]: str(UUID(b["id"])) for b in resultado["data"]})
        if pagina * resultado["pageSize"] >= resultado["total"]:
            return ids
        pagina += 1


def preparar(web: Servicio, lote: list[dict], colecciones: dict[str, str]) -> dict:
    codigo = f"tfg-windows-{len(lote)}"
    if codigo not in colecciones:
        raise SystemExit(f"Falta la colección oficial {codigo} en la copia de prueba.")
    bundle_id = colecciones[codigo]
    apps = web.leer("/api/v1/bundles/" + bundle_id)["apps"]
    if sorted(x["id"] for x in apps) != sorted(x["appId"] for x in lote):
        raise SystemExit(f"La colección {codigo} no coincide con la muestra.")
    return {"bundleId": bundle_id, "operatingSystems": ["windows"],
            "sourceSelections": {x["appId"]: x["sourceRef"] for x in lote}}


def recibir(web: Servicio, ruta: str, archivo) -> int:
    cantidad = 0
    with web.abrir(ruta + "/file", tiempo=300) as cuerpo:
        while bloque := cuerpo.read(1024 * 1024):
            cantidad += archivo.write(bloque)
    archivo.flush()
    return cantidad


def medir(web: Servicio, worker: Servicio, lote: list[dict], peticion: dict) -> dict:
    antes = medir_en_reposo(worker)
    elementos = [
        {"slug": x["slug"], "appId": x["appId"], "sourceRef": x["sourceRef"],
         "sistema": x["sistema"], "manual": False, "verificado": False}
        for x in lote
    ]
    tiempos = {"aceptacion": None, "preparacion": None, "cliente": None, "total": None}
    datos = {"lote": len(lote), "inicioUTC": ahora(), "s": tiempos, "elementos": elementos}
    inicio = perf_counter()
    try:
        with web.abrir(RUTA, peticion) as respuesta:
            trabajo = json.load(respuesta)
            datos["http"] = respuesta.status
    except HTTPError as error:
        # Un rechazo explícito cuenta en el denominador, pero no tiene ZIP ni fases.
        if not 400 <= error.code < 500:
            raise
        codigo = f"HTTP_{error.code}"
        datos.update(http=error.code, estado="REJECTED", admitidas=0, omitidas=len(lote),
                     error=codigo, finUTC=ahora(), fases=diferencias({}, {}))
        for item in elementos:
            item.update(estado="REJECTED", error=codigo)
        return datos
    tiempos["aceptacion"] = round(perf_counter() - inicio, 6)
    ruta = RUTA + "/" + trabajo["id"]
    actividad = perf_counter()
    while trabajo["status"] not in TERMINALES:
        if perf_counter() - inicio > 3600:
            raise TimeoutError("El trabajo no alcanzó un estado terminal en una hora.")
        if perf_counter() - actividad >= 5:
            web.leer(ruta + "/activity", {"phase": "waiting"})
            actividad = perf_counter()
        sleep(0.2)
        trabajo = web.leer(ruta)
    tiempos["preparacion"] = round(perf_counter() - inicio, 6)
    datos.update(estado=trabajo["status"], admitidas=trabajo["acceptedCount"],
                 omitidas=trabajo["omittedCount"], error=trabajo.get("failureCode"))
    detalle = {x["appId"]: x for x in trabajo["items"]}
    for item in elementos:
        registro = detalle.get(item["appId"], {})
        item.update(estado=registro.get("status", "OMITTED"), error=registro.get("errorCode"))

    if trabajo["status"] in CON_ARCHIVO:
        web.leer(ruta + "/activity", {"phase": "saving"})
        with tempfile.TemporaryFile() as archivo:
            transferencia = perf_counter()
            try:
                cantidad = recibir(web, ruta, archivo)
            except OSError as error:
                datos["errorEntrega"] = (f"HTTP_{error.code}" if isinstance(error, HTTPError)
                                         else type(error).__name__)
                datos["finUTC"] = ahora()
                datos["fases"] = diferencias(antes, medir_en_reposo(worker))
                return datos
            fin = perf_counter()
            tiempos["cliente"] = round(fin - transferencia, 6)
            tiempos["total"] = round(fin - inicio, 6)
            datos["finUTC"] = ahora()
            # Se validan copias para no marcar resultados si falla la comprobación global.
            verificados = [item.copy() for item in elementos]
            try:
                datos["zip"] = verificar(archivo, trabajo, verificados)
                datos["elementos"] = verificados
            except (zipfile.BadZipFile, ValueError, TypeError, KeyError) as error:
                datos["errorVerificacion"] = (str(error) if type(error) is ValueError
                                              else type(error).__name__)
        if "zip" in datos:
            try:
                with web.abrir(ruta + "/complete", {"bytesReceived": cantidad}) as confirmacion:
                    datos["confirmacion"] = confirmacion.status
            except HTTPError as error:
                # Si el ZIP ya se verificó, se debe conservar el resultado de esa entrega.
                datos["confirmacion"] = error.code
    else:
        datos["finUTC"] = ahora()
    datos["fases"] = diferencias(antes, medir_en_reposo(worker))
    return datos


def ruta_lote(carpeta: Path, ronda: int, tamano: int) -> Path:
    """Reconoce los lotes históricos para poder leerlos y evitar repetir una medición."""
    actual = carpeta / f"ronda_{ronda:02d}_tamano_{tamano:02d}.json"
    anterior = carpeta / f"r{ronda}-l{tamano}.json"
    if anterior.exists() and actual.exists():
        raise ValueError(f"Hay dos archivos para la ronda {ronda} y el lote de {tamano}.")
    return anterior if anterior.exists() else actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proyecto", help="Proyecto Compose de prueba con un solo trabajador")
    parser.add_argument("ronda", type=int, choices=(1, 2, 3))
    parser.add_argument("salida", type=Path, help="Carpeta donde guardar los resultados por lote")
    parser.add_argument("--datos", type=Path, default=DATOS, help="Carpeta con muestra.json")
    args = parser.parse_args()
    muestra = json.loads((args.datos / "muestra.json").read_text(encoding="utf-8"))
    comprobar_revision(muestra["revision"])
    lotes = muestra["lotes"]
    if ([len(g) for g in lotes] != [1, 5, 10]
            or len({x["appId"] for g in lotes for x in g}) != 16
            or any((x["sistema"], x["arquitectura"]) != ("windows", "x86_64")
                   for g in lotes for x in g)):
        raise SystemExit("La selección no coincide con el protocolo de 16 aplicaciones.")
    args.salida.mkdir(parents=True, exist_ok=True)
    destinos = [ruta_lote(args.salida, args.ronda, len(g)) for g in lotes]
    if any(p.exists() for p in destinos):
        raise SystemExit("Ya hay resultados para esta ronda. No se repiten ni sustituyen intentos.")

    web = Servicio(args.proyecto)
    worker = Servicio(args.proyecto, "download-worker", 8080)
    huella = comprobar_fuentes(args.proyecto, lotes)
    colecciones = colecciones_ensayo(web)
    peticiones = [preparar(web, g, colecciones) for g in lotes]
    web.csrf = web.leer("/api/v1/auth/csrf")["token"]
    for lote, peticion, destino in zip(lotes, peticiones, destinos):
        print(f"Ronda {args.ronda}, lote de {len(lote)}", flush=True)
        try:
            datos = medir(web, worker, lote, peticion)
        except HTTPError as error:
            raise SystemExit(f"HTTP {error.code} durante el ensayo. Revisa el trabajo en Core.") from None
        datos.update(ronda=args.ronda, revision=muestra["revision"], huellaFuentes=huella)
        guardar(destino, datos)
        print(datos["estado"], sum(x["verificado"] for x in datos["elementos"]),
              datos.get("errorVerificacion") or datos.get("errorEntrega") or datos.get("error", ""),
              datos["s"], flush=True)


if __name__ == "__main__":
    main()
