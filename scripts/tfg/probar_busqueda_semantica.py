"""Prueba de extremo a extremo del anexo D. Ejecutar desde el clon de la aplicación."""
import argparse
import json
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from preparar_modelo_e5 import MODEL, REVISION


QUERY = "custodiar las claves de mis cuentas"
EXPECTED = "tfg-cofre"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proyecto", help="Nombre del proyecto Docker Compose de la prueba")
    args = parser.parse_args()
    compose = ["docker", "compose", "-p", args.proyecto]
    address = subprocess.check_output([*compose, "port", "core-api", "8080"], text=True).strip()
    if not address.startswith("127.0.0.1:"):
        raise SystemExit("La prueba requiere que Core esté publicado en 127.0.0.1.")
    root = f"http://{address}/api/v1"

    with Path(__file__).with_name("catalogo_prueba_semantica.py").open("rb") as fixture:
        subprocess.run([*compose, "exec", "-T", "scraper-api", "python", "-"], stdin=fixture, check=True)
    subprocess.run([*compose, "run", "--build", "--no-deps", "--rm", "-T",
                    "semantic-indexer", "python", "-m", "app.indexer"], check=True)

    def search(mode):
        url = root + "/apps?" + urlencode({"query": QUERY, "status": "all", "searchMode": mode})
        with urlopen(url, timeout=60) as response:
            return json.load(response)

    literal = search("lexical")
    # El proceso HTTP carga los pesos en su primera consulta. Core puede conservar
    # durante unos segundos la respuesta de degradación de ese primer intento.
    deadline = time.monotonic() + 90
    while True:
        result = search("semantic")
        if result["appliedMode"] == "semantic" or time.monotonic() >= deadline:
            break
        time.sleep(5)
    found = [app["slug"] for app in result["data"]]
    report = {
        "query": QUERY, "expected": EXPECTED, "results": found, "lexicalTotal": literal["total"],
        **{key: result.get(key) for key in ("requestedMode", "appliedMode", "modelVersion", "indexVersion", "degradedReason")},
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if (found != [EXPECTED] or result["total"] != 1
            or literal["appliedMode"] != "lexical" or literal["total"] != 0
            or result["requestedMode"] != "semantic" or result["appliedMode"] != "semantic"
            or result.get("modelVersion") != f"{MODEL}@{REVISION}"
            or not result.get("indexVersion") or result.get("degradedReason")):
        raise SystemExit("La respuesta del catálogo no cumple los criterios de la demostración.")


if __name__ == "__main__":
    main()
