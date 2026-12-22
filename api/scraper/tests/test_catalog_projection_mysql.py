"""Contiene las pruebas de `test_catalog_projection_mysql`.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import make_url, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from alembic import command
from app.api.app_mapper import to_details
from app.core.config import get_settings
from app.core.time import utc_after, utc_now
from app.core.url_protector import UrlProtector
from app.db.enums import ResolutionStatus, ValidationStatus
from app.db.models import CatalogCounter, DownloadSource, ResolvedSource, SoftwareApp
from app.repositories.catalog import CatalogRepository
from app.repositories.catalog_projection import CatalogProjectionRepository
from app.scraper.pipeline_runtime import retry_database_pool_operation

testcontainers_mysql = pytest.importorskip("testcontainers.mysql")

MySqlContainer = testcontainers_mysql.MySqlContainer


SCRAPER_ROOT = Path(__file__).parents[1]



@pytest.fixture(scope="module")
def mysql_url() -> Iterator[str]:
    """Prepara el recurso `mysql_url` usado por las pruebas para aislar el escenario `mysql url`
    y conservar sus datos de entrada.
    """
    try:
        container = MySqlContainer("mysql:8.4.13.1").with_command(
            "--log-bin-trust-function-creators=1"
        )
        container.start()
    except Exception as exc:  # pragma: no cover - depende del runtime Docker del host
        if os.environ.get("CI"):
            pytest.fail(
                f"Docker-backed MySQL is required in CI: {exc.__class__.__name__}"
            )
        pytest.skip(f"Docker-backed MySQL unavailable: {exc.__class__.__name__}")
    try:
        connection_url = make_url(container.get_connection_url()).set(
            drivername="mysql+aiomysql"
        )
        yield connection_url.render_as_string(hide_password=False)
    finally:
        container.stop()


@pytest.mark.mysql
@pytest.mark.parametrize("sql_mode", ["", "NO_BACKSLASH_ESCAPES"])
@pytest.mark.parametrize("payload", [
    b"",
    UUID("00000000-0000-0000-0000-000000000003").bytes,
    b"\x00\xbf' OR 1=1; -- \\ \xff\x1a",
])
def test_mysql_binary_parameters_round_trip(
    mysql_url: str, sql_mode: str, payload: bytes,
) -> None:
    """Conserva UUID y bytes arbitrarios como datos al actualizar PyMySQL."""
    async def scenario() -> None:
        engine = create_async_engine(mysql_url)
        try:
            async with engine.connect() as connection:
                await connection.execute(
                    text("SET SESSION sql_mode = :mode"), {"mode": sql_mode},
                )
                assert await connection.scalar(
                    text("SELECT :payload"), {"payload": payload},
                ) == payload
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.mysql
def test_mysql_projection_backfill_triggers_rollback_and_repair(
    mysql_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Comprueba el escenario `mysql_projection_backfill_triggers_rollback_and_repair`.

    Args:
        mysql_url (str): Dirección de `mysql` que debe procesarse.
        monkeypatch (pytest.MonkeyPatch): Utilidad de pytest para sustituir dependencias durante la
            prueba.
    """
    monkeypatch.setenv("SCRAPER_DATABASE_URL_OVERRIDE", mysql_url)
    get_settings.cache_clear()
    config = Config(str(SCRAPER_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(SCRAPER_ROOT / "alembic"))
    command.upgrade(config, "20260716_0010")
    asyncio.run(seed_pre_projection_catalog(mysql_url))
    command.upgrade(config, "head")

    async def scenario() -> None:
        """Prepara el recurso
        `test_mysql_projection_backfill_triggers_rollback_and_repair.scenario` usado por las
        pruebas para aislar el escenario `test mysql projection backfill triggers rollback and
        repair.scenario` y conservar sus datos de entrada.
        """
        engine = create_async_engine(mysql_url, pool_pre_ping=True)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                projection = CatalogProjectionRepository(session)
                datetime_precision = await session.scalar(
                    text(
                        "SELECT DATETIME_PRECISION FROM information_schema.COLUMNS "
                        "WHERE TABLE_SCHEMA = DATABASE() "
                        "AND TABLE_NAME = 'software_apps' "
                        "AND COLUMN_NAME = 'updated_at'"
                    )
                )
                assert datetime_precision == 6
                retention_index = await session.scalar(text(
                    "SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) "
                    "FROM information_schema.statistics WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME='resolver_logs' AND INDEX_NAME='ix_resolver_logs_created_id'"
                ))
                assert retention_index == "created_at,id"
                await assert_counters(session, 1, 1, 0, 0)
                await session.execute(
                    text(
                        "DELETE FROM resolved_sources "
                        "WHERE id = UUID_TO_BIN('00000000-0000-0000-0000-000000000003')"
                    )
                )
                await session.execute(
                    text(
                        "DELETE FROM download_sources "
                        "WHERE id = UUID_TO_BIN('00000000-0000-0000-0000-000000000002')"
                    )
                )
                await session.execute(
                    text(
                        "DELETE FROM software_apps "
                        "WHERE id = UUID_TO_BIN('00000000-0000-0000-0000-000000000001')"
                    )
                )
                await session.commit()
                await assert_counters(session, 0, 0, 0, 0)

                now = utc_now()
                app = SoftwareApp(
                    winstall_id="Projection.Test",
                    slug="projection-test",
                    name="Projection Test",
                    normalized_name="projection test",
                    app_status="active",
                    created_at=now,
                    updated_at=now,
                )
                session.add(app)
                await session.commit()
                await assert_counters(session, 1, 0, 0, 1)
                version_before_non_transition = await counter_version(session)
                app.name = "Projection Test Renamed"
                await session.commit()
                assert await counter_version(session) == version_before_non_transition

                source = DownloadSource(
                    software_app_id=app.id,
                    operating_system="windows",
                    architecture="x86_64",
                    resolution_status=ResolutionStatus.REQUIRES_MANUAL_REVIEW.value,
                    validation_status=ValidationStatus.UNCHECKED.value,
                )
                session.add(source)
                await session.commit()
                await assert_counters(session, 1, 0, 1, 0)

                source.resolution_status = ResolutionStatus.DIRECT.value
                source.validation_status = ValidationStatus.VALID.value
                await session.commit()
                await assert_counters(session, 1, 0, 0, 1)

                first = stale_candidate(source)
                second = stale_candidate(source, filename="setup-second.exe")
                session.add_all((first, second))
                await session.commit()
                await assert_counters(session, 1, 1, 0, 0)
                async with AsyncSession(engine, expire_on_commit=False) as public_session:
                    public_app = await CatalogRepository(
                        public_session,
                        UrlProtector("projection-test-secret"),
                    ).get_app_by_public_id(str(app.id))
                    assert public_app is not None
                    assert all(
                        candidate.catalog_downloadable is True
                        for candidate_source in public_app.sources
                        for candidate in candidate_source.resolved_sources
                    )
                    assert to_details(public_app).downloadable is True

                other = SoftwareApp(
                    winstall_id="Projection.Other",
                    slug="projection-other",
                    name="Projection Other",
                    normalized_name="projection other",
                    app_status="active",
                    created_at=now,
                    updated_at=now,
                )
                session.add(other)
                await session.commit()
                await assert_counters(session, 2, 1, 0, 1)

                source.software_app_id = other.id
                await session.commit()
                await assert_app_status(session, app.id, "missing")
                await assert_app_status(session, other.id, "available")
                await assert_counters(session, 2, 1, 0, 1)

                source.software_app_id = app.id
                await session.commit()
                await assert_app_status(session, app.id, "available")
                await assert_app_status(session, other.id, "missing")
                other.app_status = "disabled"
                await session.commit()
                await assert_counters(session, 1, 1, 0, 0)

                first.validation_status = ValidationStatus.EXPIRED.value
                await session.commit()
                await assert_counters(session, 1, 1, 0, 0)

                # La deriva solo se detecta y repara mediante el comando fuera de línea.
                await session.execute(
                    text(
                        """
                        UPDATE catalog_counters
                        SET available_count = available_count - 1,
                            missing_count = missing_count + 1
                        WHERE id = 1
                        """
                    )
                )
                await session.commit()
                assert (await projection.check()).consistent is False
                assert (await projection.repair()).consistent is True
                assert (await projection.repair()).consistent is True
                await assert_counters(session, 1, 1, 0, 0)

                source_id = source.id
                app_id = app.id
                second_id = second.id
                await session.rollback()
                response = await invoke_terminal_resolution(engine, second_id)
                assert response.status_code == 409
                await session.rollback()
                await assert_app_status(session, app_id, "missing")
                await assert_counters(session, 1, 0, 0, 1)
                invalidated = await session.get(
                    ResolvedSource,
                    second_id,
                    populate_existing=True,
                )
                assert invalidated is not None
                assert invalidated.validation_status == ValidationStatus.EXPIRED.value
                assert invalidated.metadata_json["last_revalidation_error"] == (
                    "source_url_unreadable"
                )
                source = await session.get(
                    DownloadSource,
                    source_id,
                    populate_existing=True,
                )
                app = await session.get(SoftwareApp, app_id, populate_existing=True)
                assert source is not None
                assert app is not None

                source.resolution_status = ResolutionStatus.REQUIRES_MANUAL_REVIEW.value
                source.validation_status = ValidationStatus.UNCHECKED.value
                await session.commit()
                await assert_counters(session, 1, 0, 1, 0)

                await session.delete(source)
                await session.commit()
                await assert_counters(session, 1, 0, 0, 1)

                app.app_status = "disabled"
                await session.commit()
                await assert_counters(session, 0, 0, 0, 0)

                app.app_status = "active"
                await session.flush()
                await session.rollback()
                await assert_counters(session, 0, 0, 0, 0)
                assert (await projection.check()).consistent is True

                concurrent_app = SoftwareApp(
                    winstall_id="Projection.Concurrent",
                    slug="projection-concurrent",
                    name="Projection Concurrent",
                    normalized_name="projection concurrent",
                    app_status="active",
                    created_at=now,
                    updated_at=now,
                )
                session.add(concurrent_app)
                await session.commit()
                concurrent_app_id = concurrent_app.id
                source_ids = (uuid4(), uuid4())

                async def insert_review_source(source_id: UUID) -> None:
                    """Prepara el recurso
                    `test_mysql_projection_backfill_triggers_rollback_and_repair.scenario.insert_review_source`
                    usado por las pruebas para aislar el escenario `test mysql projection
                    backfill triggers rollback and repair.scenario.insert review source` y
                    conservar sus datos de entrada.

                    Args:
                        source_id: Entrada `source_id` del escenario que se mantiene estable
                            para la prueba.
                    """
                    async def insert() -> None:
                        async with AsyncSession(engine, expire_on_commit=False) as writer:
                            writer.add(
                                DownloadSource(
                                    id=source_id,
                                    software_app_id=concurrent_app_id,
                                    operating_system="windows",
                                    architecture="x86_64",
                                    resolution_status=(
                                        ResolutionStatus.REQUIRES_MANUAL_REVIEW.value
                                    ),
                                    validation_status=ValidationStatus.UNCHECKED.value,
                                )
                            )
                            await writer.commit()

                    await retry_database_pool_operation(
                        get_settings(),
                        "test:projection-insert",
                        insert,
                    )

                await asyncio.gather(
                    *(insert_review_source(source_id) for source_id in source_ids)
                )
                await assert_app_projection_counts(
                    session,
                    concurrent_app_id,
                    available=0,
                    review=2,
                )
                await assert_counters(session, 1, 0, 1, 0)
                await session.rollback()

                async def make_source_available(source_id: UUID) -> None:
                    """Construye la operación `source_available`.

                    Args:
                        source_id (UUID): Identificador de `source` utilizado por la operación.
                    """
                    async def make_available() -> None:
                        async with AsyncSession(engine, expire_on_commit=False) as writer:
                            concurrent_source = await writer.get(DownloadSource, source_id)
                            assert concurrent_source is not None
                            concurrent_source.resolution_status = ResolutionStatus.DIRECT.value
                            concurrent_source.validation_status = ValidationStatus.VALID.value
                            writer.add(stale_candidate(concurrent_source))
                            await writer.commit()

                    await retry_database_pool_operation(
                        get_settings(),
                        "test:projection-available",
                        make_available,
                    )

                await asyncio.gather(
                    *(make_source_available(source_id) for source_id in source_ids)
                )
                await session.rollback()
                await assert_app_projection_counts(
                    session,
                    concurrent_app_id,
                    available=2,
                    review=0,
                )
                await assert_counters(session, 1, 1, 0, 0)

                candidate_id = await session.scalar(
                    select(ResolvedSource.id).where(
                        ResolvedSource.download_source_id == source_ids[0]
                    )
                )
                assert candidate_id is not None
                candidate = await session.get(ResolvedSource, candidate_id)
                assert candidate is not None
                candidate.download_source_id = source_ids[1]
                await session.commit()
                assert await projected_source_count(session, source_ids[0]) == 0
                assert await projected_source_count(session, source_ids[1]) == 2
                await assert_app_projection_counts(
                    session,
                    concurrent_app_id,
                    available=1,
                    review=0,
                )
                await assert_counters(session, 1, 1, 0, 0)

                await session.execute(
                    text(
                        "UPDATE resolved_sources SET validation_status = 'expired' "
                        "WHERE download_source_id = :source_id"
                    ),
                    {"source_id": source_ids[1].bytes},
                )
                await assert_counters(session, 1, 0, 0, 1)
                await session.rollback()
                await assert_counters(session, 1, 1, 0, 0)

                await session.execute(
                    text(
                        "UPDATE download_sources SET catalog_downloadable_count = 0 "
                        "WHERE id = :source_id"
                    ),
                    {"source_id": source_ids[1].bytes},
                )
                await session.execute(
                    text(
                        "UPDATE software_apps SET catalog_review_source_count = 3 "
                        "WHERE id = :app_id"
                    ),
                    {"app_id": concurrent_app_id.bytes},
                )
                await session.commit()
                inconsistent = await projection.check()
                assert inconsistent.source_mismatches == 1
                assert inconsistent.app_mismatches == 1
                assert inconsistent.consistent is False
                assert (await projection.repair()).consistent is True
                await assert_counters(session, 1, 1, 0, 0)

                await session.execute(
                    text(
                        "DELETE FROM resolved_sources "
                        "WHERE download_source_id IN (:first_source, :second_source)"
                    ),
                    {
                        "first_source": source_ids[0].bytes,
                        "second_source": source_ids[1].bytes,
                    },
                )
                await session.commit()
                await assert_app_status(session, concurrent_app_id, "missing")
                await assert_counters(session, 1, 0, 0, 1)

                await session.execute(
                    text(
                        "DELETE FROM download_sources "
                        "WHERE id IN (:first_source, :second_source)"
                    ),
                    {
                        "first_source": source_ids[0].bytes,
                        "second_source": source_ids[1].bytes,
                    },
                )
                await session.commit()
                await assert_app_status(session, concurrent_app_id, "missing")
                await assert_counters(session, 1, 0, 0, 1)
        finally:
            await engine.dispose()

    try:
        asyncio.run(scenario())
        command.downgrade(config, "20260716_0010")
        asyncio.run(assert_projection_downgraded(mysql_url))
    finally:
        get_settings.cache_clear()


async def seed_pre_projection_catalog(mysql_url: str) -> None:
    """Prepara el recurso `seed_pre_projection_catalog` usado por las pruebas para aislar el
    escenario `seed pre projection catalog` y conservar sus datos de entrada.

    Args:
        mysql_url: Entrada `mysql_url` del escenario que se mantiene estable para la prueba.
    """
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO software_apps (
                        id, winstall_id, slug, name, normalized_name, app_status,
                        operating_systems_json, version, created_at, updated_at
                    ) VALUES (
                        UUID_TO_BIN('00000000-0000-0000-0000-000000000001'),
                        'Projection.Legacy', 'projection-legacy', 'Projection Legacy',
                        'projection legacy', 'active', JSON_ARRAY(), 0,
                        UTC_TIMESTAMP(), UTC_TIMESTAMP()
                    )
                    """
                )
            )
            await connection.execute(
                text(
                    """
                    INSERT INTO download_sources (
                        id, software_app_id, operating_system, architecture,
                        resolver_type, resolution_status, validation_status,
                        version, created_at, updated_at
                    ) VALUES (
                        UUID_TO_BIN('00000000-0000-0000-0000-000000000002'),
                        UUID_TO_BIN('00000000-0000-0000-0000-000000000001'),
                        'windows', 'x86_64', 'generic_http', 'direct', 'valid',
                        0, UTC_TIMESTAMP(), UTC_TIMESTAMP()
                    )
                    """
                )
            )
            await connection.execute(
                text(
                    """
                    INSERT INTO resolved_sources (
                        id, download_source_id, resolved_url_encrypted, final_domain,
                        filename, extension, content_type, size_bytes, score, status,
                        validation_status, checked_at, expires_at, metadata_json
                    ) VALUES (
                        UUID_TO_BIN('00000000-0000-0000-0000-000000000003'),
                        UUID_TO_BIN('00000000-0000-0000-0000-000000000002'),
                        'encrypted', 'example.test', 'legacy.exe', '.exe',
                        'application/octet-stream', 4096, 100, 'direct', 'valid',
                        UTC_TIMESTAMP() - INTERVAL 48 HOUR,
                        UTC_TIMESTAMP() - INTERVAL 24 HOUR,
                        JSON_OBJECT('validation_confidence', 'validated')
                    )
                    """
                )
            )
    finally:
        await engine.dispose()


async def invoke_terminal_resolution(engine, candidate_id: UUID):
    """Prepara el recurso `invoke_terminal_resolution` usado por las pruebas para aislar el
    escenario `invoke terminal resolution` y conservar sus datos de entrada.

    Args:
        engine: Entrada `engine` del escenario que se mantiene estable para la prueba.
        candidate_id: Entrada `candidate_id` del escenario que se mantiene estable para la
            prueba.
    """
    import httpx
    from fastapi import FastAPI

    from app.api.internal_routes import INTERNAL_SERVICE_TOKEN_HEADER, internal_router
    from app.core.config import Settings
    from app.db.session import get_session

    token = "projection-internal-token"
    settings = Settings(
        database_url_override="sqlite+aiosqlite:///:memory:",
        internal_service_token=token,
        url_protection_secret="projection-test-secret",
    )
    application = FastAPI()
    application.include_router(internal_router)
    application.dependency_overrides[get_settings] = lambda: settings

    async def override_session():
        """Prepara el doble `invoke_terminal_resolution.override_session` para aislar el
        escenario `invoke terminal resolution.override session` y permitir que la prueba
        observe la garantía que le corresponde.
        """
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    application.dependency_overrides[get_session] = override_session
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(
            f"/internal/v1/sources/{candidate_id}/resolution",
            headers={INTERNAL_SERVICE_TOKEN_HEADER: token},
        )


def stale_candidate(source: DownloadSource, *, filename: str = "setup.exe") -> ResolvedSource:
    """Prepara el recurso `stale_candidate` usado por las pruebas para aislar el escenario `stale
    candidate` y conservar sus datos de entrada.

    Args:
        source: Entrada `source` del escenario que se mantiene estable para la prueba.
        filename: Nombre que distingue el artefacto cuando la prueba crea varias resoluciones.
    """
    return ResolvedSource(
        download_source_id=source.id,
        resolved_url_encrypted="encrypted",
        final_domain="example.test",
        filename=filename,
        extension=".exe",
        content_type="application/octet-stream",
        size_bytes=4096,
        score=100,
        status=ResolutionStatus.DIRECT.value,
        validation_status=ValidationStatus.VALID.value,
        checked_at=utc_after(hours=-48),
        expires_at=utc_after(hours=-24),
        metadata_json={"validation_confidence": "validated"},
    )


async def assert_counters(
    session: AsyncSession,
    total: int,
    available: int,
    review: int,
    missing: int,
) -> None:
    """Comprueba la operación `counters`.

    Args:
        session (AsyncSession): Sesión de base de datos utilizada por la operación.
        total (int): Valor de `total` utilizado por la operación.
        available (int): Valor de `available` utilizado por la operación.
        review (int): Valor de `review` utilizado por la operación.
        missing (int): Valor de `missing` utilizado por la operación.
    """
    counters = await session.scalar(
        select(CatalogCounter)
        .where(CatalogCounter.id == 1)
        .execution_options(populate_existing=True)
    )
    assert counters is not None
    assert (
        counters.total_count,
        counters.available_count,
        counters.review_count,
        counters.missing_count,
    ) == (total, available, review, missing)
    totals = (
        await session.execute(
            text(
                "SELECT total_count, available_count, review_count, missing_count "
                "FROM catalog_counters WHERE id = 1"
            )
        )
    ).one()
    assert tuple(totals) == (total, available, review, missing)
    assert total == available + review + missing


async def counter_version(session: AsyncSession) -> int:
    """Prepara el recurso `counter_version` usado por las pruebas para aislar el escenario
    `counter version` y conservar sus datos de entrada.

    Args:
        session: Entrada `session` del escenario que se mantiene estable para la prueba.
    """
    counters = await session.get(CatalogCounter, 1, populate_existing=True)
    assert counters is not None
    return int(counters.version)


async def assert_app_status(
    session: AsyncSession,
    app_id: UUID,
    expected: str,
) -> None:
    """Comprueba la operación `app_status`.

    Args:
        session (AsyncSession): Sesión de base de datos utilizada por la operación.
        app_id (UUID): Identificador de `app` utilizado por la operación.
        expected (str): Valor de `expected` utilizado por la operación.
    """
    status = (
        await session.execute(
            select(
                SoftwareApp.catalog_status,
                SoftwareApp.catalog_review_priority,
            ).where(SoftwareApp.id == app_id)
        )
    ).one()
    assert status == (expected, expected == "review")


async def assert_app_projection_counts(
    session: AsyncSession,
    app_id: UUID,
    *,
    available: int,
    review: int,
) -> None:
    """Comprueba la operación `app_projection_counts`.

    Args:
        session (AsyncSession): Sesión de base de datos utilizada por la operación.
        app_id (UUID): Identificador de `app` utilizado por la operación.
        available (int): Valor de `available` utilizado por la operación.
        review (int): Valor de `review` utilizado por la operación.
    """
    counts = (
        await session.execute(
            select(
                SoftwareApp.catalog_available_source_count,
                SoftwareApp.catalog_review_source_count,
            ).where(SoftwareApp.id == app_id)
        )
    ).one()
    assert counts == (available, review)


async def projected_source_count(session: AsyncSession, source_id: UUID) -> int:
    """Prepara el recurso `projected_source_count` usado por las pruebas para aislar el escenario
    `projected source count` y conservar sus datos de entrada.

    Args:
        session: Entrada `session` del escenario que se mantiene estable para la prueba.
        source_id: Entrada `source_id` del escenario que se mantiene estable para la prueba.
    """
    count = await session.scalar(
        select(DownloadSource.catalog_downloadable_count).where(
            DownloadSource.id == source_id
        )
    )
    assert count is not None
    return int(count)


async def assert_projection_downgraded(mysql_url: str) -> None:
    """Comprueba la operación `projection_downgraded`.

    Args:
        mysql_url (str): Dirección de `mysql` que debe procesarse.
    """
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with AsyncSession(engine) as session:
            trigger_count = await session.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.TRIGGERS "
                    "WHERE TRIGGER_SCHEMA = DATABASE() "
                    "AND TRIGGER_NAME LIKE 'trg_%_catalog_%'"
                )
            )
            projection_column_count = await session.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND ("
                    "(TABLE_NAME = 'software_apps' AND COLUMN_NAME LIKE 'catalog_%') "
                    "OR (TABLE_NAME = 'download_sources' AND COLUMN_NAME LIKE 'catalog_%')"
                    ")"
                )
            )
            counters_present = await session.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_counters'"
                )
            )
            assert trigger_count == 0
            assert projection_column_count == 0
            assert counters_present == 0
    finally:
        await engine.dispose()


@pytest.mark.mysql
def test_mysql_shared_migrations_preserve_incompatible_history_and_apply_valid_contract(
    mysql_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Comprueba el rechazo seguro de 0021/0022 y los cambios reales en MySQL 8.4."""
    monkeypatch.setenv("SCRAPER_DATABASE_URL_OVERRIDE", mysql_url)
    get_settings.cache_clear()
    config = Config(str(SCRAPER_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(SCRAPER_ROOT / "alembic"))

    try:
        command.upgrade(config, "20260907_0020")
        asyncio.run(assert_catalog_indexes(mysql_url))

        duplicate_source_id = asyncio.run(seed_duplicate_fingerprints(mysql_url))
        with pytest.raises(
            RuntimeError,
            match="0021_aborted_duplicate_resolved_source_fingerprint",
        ):
            command.upgrade(config, "20260914_0021")
        asyncio.run(
            assert_failed_expand_preserved_history(mysql_url, duplicate_source_id)
        )

        asyncio.run(delete_source_and_app(mysql_url, duplicate_source_id))
        valid_source_id = asyncio.run(seed_single_unfingerprinted_source(mysql_url))
        command.upgrade(config, "20260914_0021")
        backfilled_fingerprint = asyncio.run(
            assert_expand_backfilled_and_published_totals(mysql_url, valid_source_id)
        )
        command.upgrade(config, "20261012_0024")
        asyncio.run(seed_pending_migration_history(mysql_url, valid_source_id))

        asyncio.run(set_evaluation_index_visible(mysql_url, True))
        with pytest.raises(RuntimeError, match="0022_aborted_index_not_measured"):
            command.upgrade(config, "head")
        asyncio.run(assert_failed_contract_preserved_history(
            mysql_url, valid_source_id, backfilled_fingerprint
        ))

        asyncio.run(set_evaluation_index_visible(mysql_url, False))
        command.upgrade(config, "head")
        asyncio.run(assert_contract_removed_compatibility_objects(
            mysql_url, valid_source_id, ScriptDirectory.from_config(config).get_current_head()
        ))
        asyncio.run(assert_snapshot_tables_removed(mysql_url))
        command.upgrade(config, "head")
    finally:
        get_settings.cache_clear()


async def assert_catalog_indexes(mysql_url: str) -> None:
    """Comprueba en la base las columnas generadas y los índices publicados por 0010/0019."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME "
                        "FROM information_schema.statistics "
                        "WHERE TABLE_SCHEMA = DATABASE() AND INDEX_NAME IN "
                        "('ix_software_apps_status_updated_name_id', "
                        "'ix_resolved_sources_catalog_downloadable', "
                        "'ix_software_apps_catalog_review_updated')"
                    )
                )
            ).all()
            indexes: dict[str, list[str]] = {}
            for row in rows:
                indexes.setdefault(str(row.INDEX_NAME), []).append(str(row.COLUMN_NAME))
            assert indexes["ix_software_apps_status_updated_name_id"]
            assert indexes["ix_resolved_sources_catalog_downloadable"]
            assert indexes["ix_software_apps_catalog_review_updated"]
            generated = await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND table_name = 'resolved_sources' "
                    "AND column_name = 'catalog_downloadable' "
                    "AND generation_expression <> ''"
                )
            )
            assert generated == 1
    finally:
        await engine.dispose()


async def seed_duplicate_fingerprints(mysql_url: str) -> UUID:
    """Crea dos filas históricas que colisionan cuando 0021 calcula su huella estable."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            now = utc_now()
            app_id = await seed_legacy_app(
                session, "Migration.Duplicate", "migration-duplicate", "Migration Duplicate", now
            )
            source = DownloadSource(
                software_app_id=app_id,
                operating_system="windows",
                architecture="x86_64",
                resolution_status=ResolutionStatus.DIRECT.value,
                validation_status=ValidationStatus.VALID.value,
            )
            source.resolved_sources = [
                stale_candidate(source, filename="duplicate.exe"),
                stale_candidate(source, filename="duplicate.exe"),
            ]
            session.add(source)
            await session.flush()
            source_id = source.id
            await session.execute(
                text(
                    "UPDATE resolved_sources SET artifact_fingerprint = NULL "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            await session.commit()
            return source_id
    finally:
        await engine.dispose()


async def seed_single_unfingerprinted_source(mysql_url: str) -> UUID:
    """Crea una fila histórica descargable para verificar backfill y totales de 0021."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            now = utc_now()
            app_id = await seed_legacy_app(
                session, "Migration.Valid", "migration-valid", "Migration Valid", now
            )
            source = DownloadSource(
                software_app_id=app_id,
                operating_system="windows",
                architecture="x86_64",
                resolution_status=ResolutionStatus.DIRECT.value,
                validation_status=ValidationStatus.VALID.value,
            )
            source.resolved_sources = [stale_candidate(source, filename="valid.exe")]
            session.add(source)
            await session.flush()
            source_id = source.id
            await session.execute(
                text(
                    "UPDATE resolved_sources SET artifact_fingerprint = NULL "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            await session.commit()
            return source_id
    finally:
        await engine.dispose()


async def seed_legacy_app(
    session: AsyncSession, winstall_id: str, slug: str, name: str, now: datetime
) -> UUID:
    """Inserta una aplicación con las columnas existentes antes de la migración bilingüe."""
    app_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO software_apps "
            "(id, winstall_id, slug, name, normalized_name, app_status, "
            "operating_systems_json, version, created_at, updated_at) "
            "VALUES (:id, :winstall_id, :slug, :name, :normalized_name, "
            "'active', '[]', 0, :now, :now)"
        ),
        {
            "id": app_id.bytes,
            "winstall_id": winstall_id,
            "slug": slug,
            "name": name,
            "normalized_name": name.lower(),
            "now": now,
        },
    )
    return app_id


async def delete_source_and_app(mysql_url: str, source_id: UUID) -> None:
    """Retira los datos incompatibles tras comprobar que 0021 no los eliminó."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            source_count = await connection.scalar(
                text("SELECT COUNT(*) FROM download_sources WHERE id = :source_id"),
                {"source_id": source_id.bytes},
            )
            assert source_count == 1
            await connection.execute(
                text("DELETE FROM resolved_sources WHERE download_source_id = :source_id"),
                {"source_id": source_id.bytes},
            )
            await connection.execute(
                text("DELETE FROM download_sources WHERE id = :source_id"),
                {"source_id": source_id.bytes},
            )
            deleted = await connection.execute(
                text("DELETE FROM software_apps WHERE winstall_id = 'Migration.Duplicate'")
            )
            assert deleted.rowcount == 1
    finally:
        await engine.dispose()


async def assert_failed_expand_preserved_history(mysql_url: str, source_id: UUID) -> None:
    """Comprueba que 0021 conserva versión, identidad y fingerprints nulos al abortar."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            ) == "20260907_0020"
            rows = (
                await connection.execute(
                    text(
                        "SELECT id, artifact_fingerprint FROM resolved_sources "
                        "WHERE download_source_id = :source_id"
                    ),
                    {"source_id": source_id.bytes},
                )
            ).all()
            assert len(rows) == 2
            assert all(row.artifact_fingerprint is None for row in rows)
    finally:
        await engine.dispose()


async def assert_expand_backfilled_and_published_totals(
    mysql_url: str,
    source_id: UUID,
) -> str:
    """Verifica el backfill, restricciones, índices invisibles y vista en MySQL."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            ) == "20260914_0021"
            fingerprint = await connection.scalar(
                text(
                    "SELECT artifact_fingerprint FROM resolved_sources "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            assert isinstance(fingerprint, str)
            assert len(fingerprint) == 64
            nullable = await connection.scalar(
                text(
                    "SELECT IS_NULLABLE FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'resolved_sources' "
                    "AND COLUMN_NAME = 'artifact_fingerprint'"
                )
            )
            assert nullable == "NO"
            unique_index = await connection.scalar(
                text(
                    "SELECT COUNT(DISTINCT INDEX_NAME) FROM information_schema.statistics "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'resolved_sources' "
                    "AND INDEX_NAME = 'uq_resolved_sources_source_fingerprint' "
                    "AND NON_UNIQUE = 0"
                )
            )
            assert unique_index == 1
            total_row = (
                await connection.execute(
                    text(
                        "SELECT total_apps, available_apps, review_apps, missing_installer_apps "
                        "FROM application_totals"
                    )
                )
            ).one()
            expected_totals = (
                await connection.execute(
                    text(
                        "SELECT COUNT(catalog_status), "
                        "COALESCE(SUM(catalog_status = 'available'), 0), "
                        "COALESCE(SUM(catalog_status = 'review'), 0), "
                        "COALESCE(SUM(catalog_status = 'missing'), 0) "
                        "FROM software_apps"
                    )
                )
            ).one()
            assert tuple(total_row) == tuple(expected_totals)
            app_status = await connection.scalar(
                text(
                    "SELECT app.catalog_status FROM software_apps AS app "
                    "JOIN download_sources AS source ON source.software_app_id = app.id "
                    "WHERE source.id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            assert app_status == "available"
            visibility = await connection.scalar(
                text(
                    "SELECT IS_VISIBLE FROM information_schema.statistics "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'software_apps' "
                    "AND INDEX_NAME = 'ix_software_apps_app_status'"
                )
            )
            assert visibility == "NO"
            return fingerprint
    finally:
        await engine.dispose()


async def set_evaluation_index_visible(mysql_url: str, visible: bool) -> None:
    """Cambia el estado físico del índice para probar el gate de 0022."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        visibility = "VISIBLE" if visible else "INVISIBLE"
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    f"ALTER TABLE software_apps ALTER INDEX "
                    f"ix_software_apps_app_status {visibility}"
                )
            )
    finally:
        await engine.dispose()


async def assert_failed_contract_preserved_history(
    mysql_url: str,
    source_id: UUID,
    expected_fingerprint: str,
) -> None:
    """Comprueba que el bloqueo de 0022 conserva versión, datos y objetos compatibles."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            ) == "20261012_0024"
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scraper_commands' "
                    "AND COLUMN_NAME = 'run_id'"
                )
            ) == 1
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.views "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'application_totals'"
                )
            ) == 1
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM resolved_sources "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            ) == 1
            fingerprint = await connection.scalar(
                text(
                    "SELECT artifact_fingerprint FROM resolved_sources "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            assert fingerprint == expected_fingerprint
            for table in ("scraper_worker_snapshots", "scraper_metric_snapshots"):
                assert await connection.scalar(text(f"SELECT COUNT(*) FROM {table}")) == 1
            assert await connection.scalar(
                text(
                    "SELECT IS_VISIBLE FROM information_schema.statistics "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'software_apps' "
                    "AND INDEX_NAME = 'ix_software_apps_app_status'"
                )
            ) == "YES"
    finally:
        await engine.dispose()


async def assert_contract_removed_compatibility_objects(
    mysql_url: str,
    source_id: UUID,
    expected_revision: str | None,
) -> None:
    """Comprueba que 0022 retira objetos evaluados y conserva artefactos ya migrados."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            ) == expected_revision
            assert await connection.scalar(
                text(
                    "SELECT app.long_description_en FROM software_apps app "
                    "JOIN download_sources source ON source.software_app_id = app.id "
                    "WHERE source.id = :source_id"
                ),
                {"source_id": source_id.bytes},
            ) == "Preserved English description"
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scraper_commands' "
                    "AND COLUMN_NAME = 'run_id'"
                )
            ) == 0
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.views "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'application_totals'"
                )
            ) == 0
            assert await connection.scalar(
                text(
                    "SELECT artifact_fingerprint FROM resolved_sources "
                    "WHERE download_source_id = :source_id"
                ),
                {"source_id": source_id.bytes},
            ) is not None
            assert await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.statistics "
                    "WHERE TABLE_SCHEMA = DATABASE() AND INDEX_NAME IN "
                    "('ix_resolved_sources_status', 'ix_scrape_runs_status', "
                    "'ix_software_app_tags_app', 'ix_software_apps_app_status')"
                )
            ) == 0
    finally:
        await engine.dispose()


async def seed_pending_migration_history(mysql_url: str, source_id: UUID) -> None:
    """Prepara datos de catálogo y caché transitoria antes de avanzar de 0024 a head."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE software_apps app JOIN download_sources source "
                    "ON source.software_app_id = app.id "
                    "SET app.long_description_en = 'Preserved English description' "
                    "WHERE source.id = :source_id"
                ),
                {"source_id": source_id.bytes},
            )
            await connection.execute(text(
                "INSERT INTO scraper_worker_snapshots "
                "(id, worker_id, stage, captured_at, expires_at) "
                "VALUES (UUID_TO_BIN(UUID()), 'migration-test', 'descriptor', NOW(), NOW())"
            ))
            await connection.execute(text(
                "INSERT INTO scraper_metric_snapshots "
                "(id, queued_scraper_so_filter, queued_so_filter_descriptor, captured_at) "
                "VALUES (UUID_TO_BIN(UUID()), 0, 0, NOW())"
            ))
    finally:
        await engine.dispose()


async def assert_snapshot_tables_removed(mysql_url: str) -> None:
    """Comprueba el resultado de retirar las tablas de snapshots en 0023."""
    engine = create_async_engine(mysql_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            remaining = await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN "
                    "('scraper_worker_snapshots', 'scraper_metric_snapshots')"
                )
            )
            assert remaining == 0
    finally:
        await engine.dispose()
