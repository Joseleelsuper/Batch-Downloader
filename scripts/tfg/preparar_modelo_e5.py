"""Descarga la revisión de E5 usada en la demostración del anexo D."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen


MODEL = "intfloat/multilingual-e5-base"
REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
WEIGHTS_SHA256 = "a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7"
FILES = (
    "config.json", "modules.json", "1_Pooling/config.json", "sentence_bert_config.json",
    "sentencepiece.bpe.model", "special_tokens_map.json", "tokenizer.json",
    "tokenizer_config.json", "README.md", "model.safetensors",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destino", type=Path, help="Carpeta nueva para el modelo")
    target = parser.parse_args().destino.resolve()
    if target.exists():
        parser.exit(1, f"Elige una carpeta nueva. Ya existe {target}\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        model = Path(temp) / "current"
        for name in FILES:
            path = model / name
            path.parent.mkdir(parents=True, exist_ok=True)
            print(f"Descargando {name}", flush=True)
            with urlopen(f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}", timeout=90) as response:
                with path.open("wb") as out:
                    shutil.copyfileobj(response, out, length=1024 * 1024)
        sha = hashlib.sha256()
        with (model / "model.safetensors").open("rb") as weights:
            for chunk in iter(lambda: weights.read(1024 * 1024), b""):
                sha.update(chunk)
        if sha.hexdigest() != WEIGHTS_SHA256:
            raise SystemExit("El SHA-256 de los pesos no coincide con la revisión de E5.")
        manifest = {
            "modelVersion": f"{MODEL}@{REVISION}", "dimensions": 768,
            "queryPrefix": "query: ", "passagePrefix": "passage: ", "minimumSimilarity": 0.82,
        }
        (model / "batch-model.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        model.rename(target)
    print(f"Modelo disponible en {target}")


if __name__ == "__main__":
    main()
