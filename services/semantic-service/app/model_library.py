"""Biblioteca local compartida por la API y el indexador en el volumen de modelos."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import IO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from app.config import Settings
from app.model_validation import (
    ALLOWED_SUFFIXES,
    ModelDescriptor,
    load_model_manifest,
    model_directory_ready,
    probe_model,
)

MAX_UPLOAD = 2 * 1024**3
MAX_EXPANDED = 4 * 1024**3
MAX_ENTRIES = 1024
MODEL_ID = re.compile(r"current|[a-f0-9]{64}")


@dataclass(frozen=True)
class Selection:
    id: str
    status: str


class ModelLibrary:
    """Conserva la instalación original y publica solo importaciones completas."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.current = Path(settings.model_dir)
        self.root = self.current.parent / "library"
        self.pending = self.root / "pending.json"
        self.selected = self.root / "selected.json"

    def path(self, model_id: str) -> Path:
        if not MODEL_ID.fullmatch(model_id):
            raise ValueError("invalid_model_id")
        return self.current if model_id == "current" else self.root / model_id

    def selection(self) -> Selection:
        for marker in (self.pending, self.selected):
            try:
                return Selection(**json.loads(marker.read_text(encoding="utf-8")))
            except FileNotFoundError:
                continue
        return Selection("current", "ready")

    def available(self) -> dict[str, ModelDescriptor]:
        result = {}
        for path in [self.current, *sorted(self.root.glob("?" * 64))]:
            key = "current" if path == self.current else path.name
            name = self.settings.model_manifest_name
            if MODEL_ID.fullmatch(key) and model_directory_ready(path, manifest_name=name):
                result[key] = load_model_manifest(path, manifest_name=name)
        return result

    def activate(self, model_id: str) -> None:
        selected = self.selection()
        if selected.status == "pending" or selected == Selection(model_id, "ready"):
            raise FileExistsError("activation_conflict")
        if model_id not in self.available():
            raise FileNotFoundError("unknown_model")
        self._publish(model_id, "pending")

    def _publish(self, model_id: str, status: str) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.root, delete=False) as marker:
            marker.write(json.dumps({"id": model_id, "status": status}).encode())
        path = Path(marker.name)
        try:
            if status == "pending":
                # Solo una petición puede crear el marcador, incluso entre procesos.
                os.link(path, self.pending)
            else:
                path.replace(self.selected)
                self.pending.unlink()
        finally:
            path.unlink(missing_ok=True)

    def finish(self, model_id: str, *, success: bool) -> None:
        self._publish(model_id, "ready" if success else "failed")

    def install(self, archive: IO[bytes], metadata: dict[str, object]) -> str:
        # Validar los campos editables antes de descomprimir y cargar los pesos.
        descriptor = ModelDescriptor.from_manifest({**metadata, "dimensions": 1})
        version = descriptor.model_version
        key = hashlib.sha256(version.encode()).hexdigest()
        destination = self.path(key)
        if destination.exists() or any(
            m.model_version == version for m in self.available().values()
        ):
            raise FileExistsError("duplicate_model")
        self.root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.root) as staging:
            directory = _unpack(archive, Path(staging) / "model")
            _check_modules(directory)
            _check_weights(directory)
            descriptor, _ = probe_model(
                directory, descriptor, device=self.settings.device, detect_dimensions=True,
            )
            manifest = {**metadata, "modelVersion": version, "dimensions": descriptor.dimensions}
            (directory / self.settings.model_manifest_name).write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8",
            )
            directory.rename(destination)
        return key


def _safe_path(entry: ZipInfo) -> PurePosixPath:
    name = entry.orig_filename
    path = PurePosixPath(name)
    if (
        not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name
        or ":" in name or "\x00" in name or ".cache" in path.parts or len(path.parts) > 12
        or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1
        or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
    ):
        raise ValueError("invalid_model_zip")
    if not entry.is_dir() and path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError("unsupported_model_file")
    return path


def _unpack(archive: IO[bytes], target: Path) -> Path:
    with ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED:
            raise ValueError("model_too_large")
        files = [(_safe_path(entry), entry) for entry in entries]
        names: set[str] = set()
        for relative, entry in files:
            if entry.is_dir():
                continue
            if str(relative).casefold() in names:
                raise ValueError("invalid_model_zip")
            names.add(str(relative).casefold())
            output = target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024**2)
    if not names:
        raise ValueError("invalid_model_zip")
    children = list(target.iterdir())
    return children[0] if len(children) == 1 and children[0].is_dir() else target


def _check_weights(directory: Path) -> None:
    """Un índice de pesos fragmentados solo puede referirse a ficheros del propio ZIP."""
    for index in directory.rglob("*.safetensors.index.json"):
        shards = json.loads(index.read_text(encoding="utf-8"))["weight_map"].values()
        for name in set(shards):
            if (
                not re.fullmatch(r"[\w.-]+\.safetensors", name)
                or not (index.parent / name).is_file()
            ):
                raise ValueError("invalid_model_zip")


def _check_modules(directory: Path) -> None:
    """Limita los módulos de Sentence Transformers a componentes locales conocidos."""
    modules = directory / "modules.json"
    if not modules.exists():
        return  # Transformers estándar con pooling predeterminado.
    allowed = {
        "sentence_transformers.models.Transformer",
        "sentence_transformers.models.Pooling",
        "sentence_transformers.models.Normalize",
        "sentence_transformers.base.modules.transformer.Transformer",
        "sentence_transformers.sentence_transformer.modules.pooling.Pooling",
        "sentence_transformers.sentence_transformer.modules.normalize.Normalize",
    }
    for module in json.loads(modules.read_text(encoding="utf-8")):
        if module["type"] not in allowed or not re.fullmatch(r"[\w-]*", module["path"]):
            raise ValueError("unsupported_model_module")
