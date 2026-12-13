"""Importación local, selección persistente y reconstrucción del índice único."""
import io
import json
import stat
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import http_context, indexer, model_router
from app.config import Settings
from app.embeddings import RegisteredModel
from app.main import app
from app.model_library import ModelLibrary, Selection
from app.model_validation import load_model_manifest, model_directory_ready

PATH = "/internal/v1/semantic/models"
PARAMS = {"version": "unit-v2", "minimumSimilarity": 0.6, "queryPrefix": "query: "}


def archive(*extra, root="sample/"):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as stream:
        stream.writestr(root + "model.safetensors", b"fixture")
        stream.writestr(root + "sentencepiece.bpe.model", "fixture")
        stream.writestr(root + "README.md", "model card")
        for name, value in extra:
            stream.writestr(name, value)
    return data.getvalue()


@pytest.fixture
def library(tmp_path, monkeypatch):
    settings = Settings(model_dir=str(tmp_path / "current"))
    result = ModelLibrary(settings)
    monkeypatch.setattr(model_router, "library", result)
    monkeypatch.setattr(http_context, "settings", settings)
    monkeypatch.setattr(http_context, "runtime", None)
    model = Mock()
    model.get_embedding_dimension.return_value = 3
    model.encode.return_value = np.ones((2, 3))
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Mock(
            return_value=model,
        )),
    )
    return result


@pytest.fixture
def client(library, monkeypatch):
    monkeypatch.setattr(http_context.require_internal_service_token, "_expected_token", "test")
    return TestClient(app, headers={"X-Internal-Service-Token": "test"})


def upload(client, data, **params):
    return client.post(
        PATH, content=data, params={**PARAMS, **params},
        headers={"Content-Type": "application/zip"},
    )


@pytest.mark.parametrize("root", ["", "sample/"])
def test_upload_generates_manifest_without_activation(library, client, root):
    response = upload(client, archive((root + "batch-model.json", "{}"), root=root))
    assert response.status_code == 201
    key = response.json()["id"]
    folder = library.path(key)
    descriptor = load_model_manifest(folder)
    assert descriptor.dimensions == 3 and descriptor.query_prefix == "query: "
    assert library.selection() == Selection("current", "ready")
    assert client.get(PATH).json()["models"][0]["version"] == "unit-v2"
    assert upload(client, archive()).status_code == 409
    assert model_directory_ready(folder)
    (folder / "extra.unknown").touch()
    assert not model_directory_ready(folder)


@pytest.mark.parametrize("name", [
    "sample/unknown.xyz", "sample/file.py", "sample/weights.bin", "sample/../outside.txt",
    "/outside.txt", r"..\outside.txt", "C:/outside.txt", "sample/MODEL.safetensors",
])
def test_bad_files_leave_no_model(library, client, name):
    assert upload(client, archive((name, "bad"))).status_code == 422
    assert not list(library.root.iterdir())


def test_no_links_custom_classes_or_external_modules(client):
    link = zipfile.ZipInfo("sample/link.txt")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    assert upload(client, archive((link, "outside.txt"))).status_code == 422
    for module, path in [("custom.Model", ""), ("sentence_transformers.models.Pooling", "..")]:
        modules = json.dumps([{"type": module, "path": path}])
        result = upload(client, archive(("sample/modules.json", modules)))
        assert result.json()["code"] == "unsupported_model_module"


def test_invalid_archive_and_nonlocal_weight_references(client):
    assert upload(client, b"not a zip").json()["code"] == "invalid_model_zip"
    for shard in ("../model.safetensors", "file.bin", "missing.safetensors"):
        index = json.dumps({"weight_map": {"layer": shard}})
        result = upload(client, archive(("sample/model.safetensors.index.json", index)))
        assert result.json()["code"] == "invalid_model_zip"
    assert upload(client, archive(), queryPrefix="a\x00b").status_code == 422


def test_rejects_bad_dimensions_nonfinite_probe_and_large_files(client, monkeypatch):
    model = sys.modules["sentence_transformers"].SentenceTransformer.return_value
    model.get_embedding_dimension.return_value = 2001
    assert upload(client, archive()).json()["code"] == "semantic_model_manifest_dimensions_invalid"
    model.get_embedding_dimension.return_value = 3
    model.encode.return_value[0, 0] = np.nan
    assert upload(client, archive()).status_code == 422
    assert upload(client, archive(), minimumSimilarity=2).status_code == 422
    monkeypatch.setattr("app.model_library.MAX_EXPANDED", 1)
    assert upload(client, archive()).json()["code"] == "model_too_large"
    monkeypatch.setattr(model_router, "MAX_UPLOAD", 1)
    assert upload(client, archive()).status_code == 413


def test_access_and_confirmation(client, library):
    assert TestClient(app).get(PATH).status_code == 401
    assert TestClient(app).post(PATH, params=PARAMS).status_code == 401
    key = upload(client, archive()).json()["id"]
    url = f"{PATH}/{key}/activate"
    assert client.post(url).status_code == 400
    assert client.post(url + "?confirmed=true").status_code == 202
    assert client.post(url + "?confirmed=true").status_code == 409
    assert ModelLibrary(library.settings).selection() == Selection(key, "pending")


@pytest.mark.parametrize("success", [True, False])
def test_activation_reindexes_both_collections_and_supports_retry(
    client, library, success, monkeypatch,
):
    key = upload(client, archive()).json()["id"]
    library.activate(key)
    worker = indexer.SemanticIndexer(library.settings)
    worker.open = Mock()
    worker.close = Mock()
    worker.run_once = Mock(return_value={"indexed": 2, "expected": 2})
    worker.run_scheduled = Mock()
    bundles = Mock(return_value={"acknowledged": success})
    monkeypatch.setattr(indexer, "SemanticIndexer", lambda: worker)
    monkeypatch.setattr(indexer, "WorkerHeartbeat", Mock())
    monkeypatch.setattr(indexer, "synchronize_bundles", bundles)
    monkeypatch.setattr(sys, "argv", ["semantic-indexer", "--loop"])
    monkeypatch.setattr(indexer.time, "sleep", Mock(side_effect=InterruptedError))
    with pytest.raises(InterruptedError):
        indexer.main()
    worker.run_once.assert_called_once()
    worker.run_scheduled.assert_not_called()
    bundles.assert_called_once_with(worker)
    assert worker.settings.model_dir == str(library.path(key))
    assert library.selection() == Selection(key, "ready" if success else "failed")
    if not success:
        library.activate(key)
        assert library.selection().status == "pending"


def test_runtime_switches_only_when_index_matches_selection(client, library):
    first = upload(client, archive()).json()["id"]
    library.path(first).rename(library.current)
    old = RegisteredModel("unit-v2", 3, "query: ", "", 0.6)
    initial = http_context.runtime_for(old)
    key = upload(client, archive(), version="new").json()["id"]
    library.activate(key)
    with pytest.raises(RuntimeError, match="semantic_model_unavailable"):
        http_context.runtime_for(old)
    library.finish(key, success=True)
    new = RegisteredModel("new", 3, "query: ", "", 0.6)
    assert http_context.runtime_for(new) is not initial
    library.activate("current")
    library.finish("current", success=True)
    assert http_context.runtime_for(old).model_dir == str(library.current)
