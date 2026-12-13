"""Sincroniza el catalogo y genera embeddings para el modelo de la carpeta actual."""
from __future__ import annotations

import argparse
import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.bundle_indexer import synchronize_bundles
from app.config import Settings, get_settings
from app.database import Database
from app.embeddings import EmbeddingRuntime
from app.heartbeat import WorkerHeartbeat
from app.model_library import ModelLibrary
from app.model_validation import model_directory_ready, validate_model_directory
from app.store import SemanticStore

logger = logging.getLogger("semantic-indexer")


class SemanticIndexer:
    """Construye el unico indice semantico a partir de la ranura local."""

    def __init__(
        self,
        settings: Settings | None = None,
        database: Database | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.database = database or Database(self.settings)
        self.store = SemanticStore(self.database)
        self._owns_database = database is None

    def open(self) -> None:
        if self._owns_database:
            self.database.open()
            self.database.verify_schema()

    def close(self) -> None:
        if self._owns_database:
            self.database.close()

    def run_once(
        self,
        *,
        progress: Callable[[str, int, int], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
        source_run_id: str | None = None,
    ) -> dict[str, object]:
        descriptor, _validation = validate_model_directory(
            Path(self.settings.model_dir),
            device=self.settings.device,
            manifest_name=self.settings.model_manifest_name,
        )
        with self.database.exclusive_background_operation():
            model = self.store.ensure_model(descriptor)
            seen, changed, removed = self._synchronize_documents(
                model.model_version,
                progress,
                cancelled,
            )
            runtime = EmbeddingRuntime(
                model,
                model_dir=self.settings.model_dir,
                cache_dir=self.settings.model_runtime_cache_dir,
                device=self.settings.device,
                batch_size=self.settings.index_batch_size,
            )
            owner = f"indexer-{uuid.uuid4()}"
            embedded = 0
            expected = self._active_document_count()
            while True:
                if cancelled and cancelled():
                    raise InterruptedError("semantic_operation_cancelled")
                jobs = self.store.claim_jobs(
                    model_version=model.model_version,
                    owner=owner,
                    limit=self.settings.index_batch_size,
                    lease_seconds=self.settings.index_lease_seconds,
                )
                if not jobs:
                    break
                try:
                    vectors = runtime.encode_documents([job["content"] for job in jobs])
                    self.store.complete_jobs(
                        model_version=model.model_version,
                        jobs=jobs,
                        embeddings=vectors,
                    )
                    embedded += len(jobs)
                    if progress:
                        progress("indexing", embedded, expected)
                except Exception as exception:
                    self.store.fail_jobs(jobs, exception.__class__.__name__)
                    raise
            coverage = self.store.coverage_and_promote(model.model_version)
            acknowledged = (
                self.store.acknowledge_scrape_run(model.model_version, source_run_id)
                if source_run_id else False
            )
            if progress:
                progress(
                    "finalizing",
                    int(coverage["indexed"]),
                    int(coverage["expected"]),
                )
            return {
                "modelVersion": model.model_version,
                "seen": seen,
                "changed": changed,
                "removed": removed,
                "embedded": embedded,
                "scrapeRunId": source_run_id,
                "scrapeRunAcknowledged": acknowledged,
                **coverage,
            }

    def run_scheduled(self) -> dict[str, object] | None:
        """Procesa finales nuevos a cualquier hora y conserva el barrido nocturno periódico."""
        source_run_id = self._latest_scrape_run_id()
        pending_run = source_run_id is not None and source_run_id != self.store.last_scrape_run_id()
        if not pending_run and not self.settings.background_window_open():
            return None
        return self.run_once(source_run_id=source_run_id)

    def _latest_scrape_run_id(self) -> str | None:
        """Lee una señal durable antes del barrido para no consumir finales posteriores."""
        response = httpx.get(
            self.settings.scraper_api_url.rstrip("/") + "/internal/v1/semantic/source-status",
            headers={
                "X-Internal-Service-Token": self.settings.internal_service_token.get_secret_value(),
            },
            timeout=30,
        )
        response.raise_for_status()
        source = response.json()
        return str(uuid.UUID(source["runId"])) if source is not None else None

    def _active_document_count(self) -> int:
        def query(connection: Any) -> int:
            row = connection.execute(
                "SELECT count(*) AS count FROM semantic_documents WHERE active"
            ).fetchone()
            return int(row["count"]) if row else 0

        return self.database.run(query)

    def _synchronize_documents(
        self,
        model_version: str,
        progress: Callable[[str, int, int], None] | None,
        cancelled: Callable[[], bool] | None,
    ) -> tuple[int, int, int]:
        started = datetime.now(UTC)
        next_after: str | None = None
        seen = changed = 0
        headers = {
            "X-Internal-Service-Token": (
                self.settings.internal_service_token.get_secret_value()
            )
        }
        with httpx.Client(
            base_url=self.settings.scraper_api_url.rstrip("/"),
            headers=headers,
            timeout=30,
        ) as client:
            while True:
                if cancelled and cancelled():
                    raise InterruptedError("semantic_operation_cancelled")
                params: dict[str, str | int] = {"limit": 500}
                if next_after:
                    params["afterAppId"] = next_after
                response = client.get(
                    "/internal/v1/semantic/documents",
                    params=params,
                )
                response.raise_for_status()
                page = response.json()
                documents = page.get("documents") or []
                changed += self.store.upsert_document_page(
                    documents,
                    model_version=model_version,
                    seen_at=started,
                )
                seen += len(documents)
                if progress:
                    progress("syncing", seen, 0)
                next_after = page.get("nextAfterAppId")
                if not next_after:
                    break
        return seen, changed, self.store.finish_sweep(started, model_version=model_version)


def _activate(
    indexer: SemanticIndexer, library: ModelLibrary, model_id: str, heartbeat: WorkerHeartbeat,
) -> None:
    """La petición persiste hasta reconstruir ambas colecciones, incluso tras un reinicio."""
    try:
        report = indexer.run_once()
        bundles = synchronize_bundles(indexer)
        if report["expected"] != report["indexed"] or (bundles and not bundles.get("acknowledged")):
            raise RuntimeError("semantic_activation_incomplete")
    except Exception as error:
        heartbeat.failure(error)
        logger.exception("semantic_activation_failed")
        library.finish(model_id, success=False)
        raise
    library.finish(model_id, success=True)
    heartbeat.success()


def _wait_for_activation(library: ModelLibrary, interval: float) -> None:
    deadline = time.monotonic() + interval
    while not library.pending.exists():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(5.0, remaining))


def _ordinary_cycle(indexer: SemanticIndexer, heartbeat: WorkerHeartbeat, loop: bool) -> None:
    try:
        bundle_report = synchronize_bundles(indexer)
        if bundle_report is not None:
            logger.info("bundle_semantic_index_completed %s", bundle_report)
    except Exception as exception:
        heartbeat.failure(exception)
        logger.exception(
            "bundle_semantic_index_failed error=%s", exception.__class__.__name__,
        )
        if not loop:
            raise
    try:
        report = indexer.run_scheduled() if loop else indexer.run_once()
        if report is not None:
            logger.info("semantic_index_completed %s", report)
        heartbeat.success()
    except Exception as exception:
        heartbeat.failure(exception)
        logger.exception(
            "semantic_index_failed error=%s",
            exception.__class__.__name__,
        )
        if not loop:
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Sincroniza MySQL con pgvector")
    parser.add_argument("--loop", action="store_true")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    indexer = SemanticIndexer()
    indexer.open()
    heartbeat = WorkerHeartbeat(
        indexer.database,
        "indexer",
        interval_seconds=indexer.settings.worker_heartbeat_interval_seconds,
    )
    heartbeat.start()
    base = indexer.settings
    library = ModelLibrary(base)
    interval = max(5.0, base.index_interval_seconds)
    try:
        while True:
            selection = library.selection()
            path = library.path(selection.id)
            indexer.settings = base.model_copy(update={"model_dir": str(path)})
            if selection.status == "pending":
                try:
                    _activate(indexer, library, selection.id, heartbeat)
                except Exception:
                    if not arguments.loop:
                        raise
                if not arguments.loop:
                    break
                _wait_for_activation(library, interval)
                continue
            if arguments.loop and not model_directory_ready(
                path, manifest_name=base.model_manifest_name,
            ):
                heartbeat.success()
                time.sleep(5)
                continue
            if selection.status == "failed":
                if not arguments.loop:
                    raise RuntimeError("semantic_activation_requires_retry")
            else:
                _ordinary_cycle(indexer, heartbeat, arguments.loop)
            if not arguments.loop:
                break
            _wait_for_activation(library, interval)
    finally:
        heartbeat.close()
        indexer.close()


if __name__ == "__main__":
    main()
