"""Comprueba decisiones de horario, reintento y consumo de finales del Scraper."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app import indexer as worker
from app.config import Settings
from app.indexer import SemanticIndexer


@pytest.mark.parametrize("install_model", [False, True])
def test_indexer_waits_for_model_before_starting_any_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path, install_model: bool,
) -> None:
    model_dir = tmp_path / "current"
    indexer = SemanticIndexer(Settings(model_dir=str(model_dir)))
    heartbeat = Mock()
    synchronize_bundles = Mock()
    run_scheduled = Mock()
    monkeypatch.setattr(indexer, "open", lambda: None)
    monkeypatch.setattr(indexer, "close", lambda: None)
    monkeypatch.setattr(indexer, "run_scheduled", run_scheduled)
    monkeypatch.setattr(worker, "SemanticIndexer", lambda: indexer)
    monkeypatch.setattr(worker, "WorkerHeartbeat", lambda *_args, **_kwargs: heartbeat)
    monkeypatch.setattr(worker, "synchronize_bundles", synchronize_bundles)
    monkeypatch.setattr("sys.argv", ["semantic-indexer", "--loop"])

    def end_loop(_seconds: float) -> None:
        if install_model and not model_dir.exists():
            synchronize_bundles.assert_not_called()
            run_scheduled.assert_not_called()
            model_dir.mkdir()
            (model_dir / "batch-model.json").write_text(json.dumps({
                "modelVersion": "local-model-v1", "dimensions": 2,
                "queryPrefix": "query: ", "passagePrefix": "passage: ",
                "minimumSimilarity": 0.5,
            }), encoding="utf-8")
            (model_dir / "model.safetensors").touch()
            return
        raise InterruptedError("test_cycle_complete")

    monkeypatch.setattr(worker.time, "sleep", end_loop)
    with pytest.raises(InterruptedError, match="test_cycle_complete"):
        worker.main()

    assert synchronize_bundles.call_count == int(install_model)
    assert run_scheduled.call_count == int(install_model)
    assert heartbeat.success.call_count == 1 + int(install_model)


@pytest.mark.parametrize(
    ("window", "source", "last", "runs"),
    ((False, "new", "old", True), (False, "same", "same", False),
     (False, None, None, False), (True, None, None, True), (True, "same", "same", True)),
)
def test_finished_run_bypasses_window_and_duplicates_wait(
    monkeypatch: pytest.MonkeyPatch, window, source, last, runs,
) -> None:
    indexer = SemanticIndexer(Settings())
    indexer.settings = SimpleNamespace(background_window_open=lambda: window)
    monkeypatch.setattr(indexer, "_latest_scrape_run_id", lambda: source)
    monkeypatch.setattr(indexer.store, "last_scrape_run_id", lambda: last)
    calls = []
    monkeypatch.setattr(
        indexer, "run_once", lambda **kwargs: calls.append(kwargs) or {"complete": True},
    )
    report = indexer.run_scheduled()
    assert calls == ([{"source_run_id": source}] if runs else [])
    assert (report is not None) is runs


def test_completion_during_indexing_and_failure_are_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indexer = SemanticIndexer(Settings())
    indexer.settings = SimpleNamespace(background_window_open=lambda: False)
    state = {"source": "first", "last": None}
    monkeypatch.setattr(indexer, "_latest_scrape_run_id", lambda: state["source"])
    monkeypatch.setattr(indexer.store, "last_scrape_run_id", lambda: state["last"])
    calls = []

    def run_once(*, source_run_id):
        calls.append(source_run_id)
        if len(calls) == 1:
            raise RuntimeError("temporary")
        if len(calls) == 2:
            return {"complete": False}
        state["last"] = source_run_id
        state["source"] = "second"
        return {"complete": True}

    monkeypatch.setattr(indexer, "run_once", run_once)
    with pytest.raises(RuntimeError, match="temporary"):
        indexer.run_scheduled()
    assert indexer.run_scheduled() == {"complete": False}
    assert indexer.run_scheduled() == {"complete": True}
    assert indexer.run_scheduled() == {"complete": True}
    assert indexer.run_scheduled() is None
    assert calls == ["first", "first", "first", "second"]


def test_source_status_uses_internal_auth_and_propagates_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indexer = SemanticIndexer(Settings(internal_service_token="test-token"))
    requested = []

    def get(url, *, headers, timeout):
        requested.append((url, headers, timeout))
        return httpx.Response(503, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    with pytest.raises(httpx.HTTPStatusError):
        indexer._latest_scrape_run_id()
    assert requested == [(
        "http://scraper-api:8000/internal/v1/semantic/source-status",
        {"X-Internal-Service-Token": "test-token"}, 30,
    )]
