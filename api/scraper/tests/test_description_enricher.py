"""Contiene las pruebas de `test_description_enricher`.
"""
import json
from uuid import uuid4

import httpx
import pytest
import respx

from app.core.config import Settings
from app.db.models import SoftwareApp, SoftwareAppTag
from app.scraper.description_enricher import (
    AppDescriptionEnricher,
    AppDescriptionLLMClient,
    GeneratedDescription,
    LLMGenerationError,
    build_embedding_text,
    description_input_hash,
    embedding_content_hash,
    parse_description_payload,
)
from app.scraper.llm import (
    InMemoryModelCooldownStore,
    cooldown_from_headers,
    parse_duration_seconds,
)


class NoopRateLimiter:
    """Agrupa los escenarios de prueba de `NoopRateLimiter`.
    """
    async def wait_for_slot(self):
        """Ejecuta `wait_for_slot` dentro de `NoopRateLimiter`.
        """
        return None


class FakeClock:
    """Agrupa los escenarios de prueba de `FakeClock`.
    """
    def __init__(self) -> None:
        """Inicializa una instancia de `FakeClock`.
        """
        self.now = 0.0


    def __call__(self) -> float:
        """Ejecuta la instancia como una operación invocable.

        Returns:
            float: Resultado producido por la operación.
        """
        return self.now

    def advance(self, seconds: float) -> None:
        """Ejecuta `advance` dentro de `FakeClock`.

        Args:
            seconds (float): Valor de `seconds` utilizado por la operación.
        """
        self.now += seconds


def make_app(**overrides) -> SoftwareApp:
    """Construye la operación `app`.

    Args:
        **overrides (Any): Valor de `overrides` utilizado por la operación.

    Returns:
        SoftwareApp: Resultado producido por la operación.
    """
    app = SoftwareApp(
        id=uuid4(),
        winstall_id=overrides.get("winstall_id", "Vendor.App"),
        slug="vendor-app",
        name=overrides.get("name", "Vendor App"),
        normalized_name="vendor app",
        description=overrides.get("description", "Short description."),
        publisher=overrides.get("publisher", "Vendor"),
        official_url=overrides.get("official_url", "https://example.com/app"),
        latest_version="1.0.0",
        app_status="active",
        long_description_status="pending",
    )
    app.tags = [
        SoftwareAppTag(
            id=uuid4(),
            software_app_id=app.id,
            tag=tag,
            normalized_tag=tag,
            source="winstall",
        )
        for tag in overrides.get("tags", ["utility"])
    ]
    app.sources = []
    return app


def test_description_input_hash_changes_when_core_evidence_changes() -> None:
    """Comprueba el escenario `description_input_hash_changes_when_core_evidence_changes`.
    """
    baseline = description_input_hash(make_app())

    assert description_input_hash(make_app(tags=["productivity"])) != baseline
    assert description_input_hash(make_app(description="Different.")) != baseline
    assert description_input_hash(make_app(publisher="Other Vendor")) != baseline
    assert description_input_hash(make_app(official_url="https://example.org/app")) != baseline


def test_english_description_is_indexed_for_semantic_search() -> None:
    app = make_app()
    baseline = embedding_content_hash(app)
    app.long_description_en = "English description of this application."

    assert "English description of this application." in build_embedding_text(app)
    assert embedding_content_hash(app) != baseline


@pytest.mark.asyncio
@respx.mock
async def test_openai_responses_supports_web_search(monkeypatch) -> None:
    monkeypatch.setenv("SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED", "true")
    route = respx.post("https://api.openai.com/v1/responses").mock(return_value=httpx.Response(
        200, json={"status": "completed", "output": [
            {"type": "reasoning", "summary": []},
            {"type": "web_search_call", "id": "ws_1", "status": "completed"},
            {"type": "message", "content": [{"type": "output_text", "text":
                '{"long_description_es":"Descripción válida.",'
                '"long_description_en":"Valid description."}'}]},
        ]},
    ))
    result = await AppDescriptionLLMClient(Settings(
        _env_file=None, llm_openai_api_key="openai-key",
    ), rate_limiter=NoopRateLimiter()).generate({"name": "Vendor App", "publisher": "Vendor"})
    assert result.provider == "openai"
    assert result.model == "gpt-6-luna"
    payload = json.loads(route.calls[0].request.content)
    assert payload["model"] == "gpt-6-luna"
    assert payload["store"] is False
    assert payload["tools"] == [{"type": "web_search", "search_context_size": "low"}]
    assert "text" not in payload  # Web Search rechaza el modo json_object.
    assert "confirmar la identidad" in payload["instructions"]
    assert "sin acceso web" not in payload["instructions"]
    assert "no dispones de acceso web" not in payload["input"]
    assert "probable con cautela" not in payload["input"]
    assert "sin mínimo obligatorio" in payload["input"]
    assert "insufficient_evidence" in payload["input"]
    assert result.description == "Descripción válida."
    assert result.description_en == "Valid description."
    assert len(respx.calls) == 1


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("enabled", [None, "false"])
async def test_openai_omits_web_search_by_default_or_when_disabled(monkeypatch, enabled) -> None:
    key = "SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED"
    if enabled is None:
        monkeypatch.delenv(key, raising=False)
    else:
        monkeypatch.setenv(key, enabled)
    route = respx.post("https://api.openai.com/v1/responses").mock(return_value=httpx.Response(
        200, json={"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text", "text":
                '{"long_description_es":"Descripción válida.","long_description_en":"Valid."}'}]},
        ]},
    ))
    await AppDescriptionLLMClient(Settings(
        _env_file=None, llm_openai_api_key="openai-key",
    ), rate_limiter=NoopRateLimiter()).generate({"name": "Vendor App"})
    payload = json.loads(route.calls[0].request.content)
    assert "tools" not in payload
    assert "búsqueda web" not in payload["instructions"]


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("failure", [401, 402, 403, 429, 503, "timeout", "network",
                                    "incomplete", "invalid_json", "missing_english",
                                    "insufficient_evidence", "empty"])
async def test_openai_failures_do_not_trigger_other_requests(failure) -> None:
    if isinstance(failure, int):
        response = httpx.Response(failure)
    else:
        content = {
            "invalid_json": "invalid", "missing_english": '{"long_description_es":"Solo ES"}',
            "insufficient_evidence": '{"error":"insufficient_evidence"}', "empty": "",
        }.get(failure, "{}")
        response = httpx.Response(200, json={
            "status": "incomplete" if failure == "incomplete" else "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": content}]}],
        })
    kwargs = {"return_value": response}
    if failure in {"timeout", "network"}:
        kwargs = {"side_effect": httpx.ReadTimeout("timeout") if failure == "timeout"
                  else httpx.ConnectError("network")}
    respx.post("https://api.openai.com/v1/responses").mock(**kwargs)
    client = AppDescriptionLLMClient(Settings(
        _env_file=None, llm_openai_api_key="openai-key",
    ), rate_limiter=NoopRateLimiter())
    with pytest.raises(LLMGenerationError) as error:
        await client.generate({"name": "Vendor App"})
    assert error.value.provider == "openai"
    assert error.value.model == "gpt-6-luna"
    assert len(respx.calls) == 1


@pytest.mark.asyncio
async def test_missing_key_and_openai_cooldown() -> None:
    settings = Settings(_env_file=None)
    client = AppDescriptionLLMClient(settings, rate_limiter=NoopRateLimiter())
    assert not client.has_provider()
    with pytest.raises(LLMGenerationError, match="llm_provider_not_configured"):
        await client.generate({"name": "App"})
    settings.llm_openai_api_key = "test-key"
    client.cooldowns.start(client._openai(), reason="http_429", seconds=60)
    assert client.has_provider()
    with pytest.raises(LLMGenerationError, match="llm_models_cooling_down"):
        await client.generate({"name": "App"})


def test_parse_description_payload_rejects_insufficient_evidence() -> None:
    with pytest.raises(LLMGenerationError, match="insufficient_evidence"):
        parse_description_payload('{"error":"insufficient_evidence"}')


def test_parse_description_payload_accepts_json_wrapped_in_provider_text() -> None:
    """Tolera razonamiento o texto de cortesía sin relajar la forma del resultado."""
    description, description_en = parse_description_payload(
        '<think>Comprobando evidencia.</think>\n'
        '{"long_description_es":"Descripción válida del proveedor.",'
        '"long_description_en":"Valid provider description."}\n'
        "Fin."
    )

    assert description == "Descripción válida del proveedor."
    assert description_en == "Valid provider description."


def test_parse_description_payload_rejects_missing_english_version() -> None:
    with pytest.raises(LLMGenerationError, match="missing_long_description_en"):
        parse_description_payload('{"long_description_es":"Descripción solamente."}')


@pytest.mark.asyncio
@respx.mock
async def test_rate_limited_model_is_not_retried_until_its_cooldown_expires() -> None:
    """Comprueba el escenario `rate_limited_model_is_not_retried_until_its_cooldown_expires`.
    """
    clock = FakeClock()
    cooldowns = InMemoryModelCooldownStore(monotonic=clock)
    settings = Settings(
        _env_file=None,
        llm_openai_api_key="openai-key",
        llm_request_timeout_seconds=5,
    )
    route = respx.post("https://api.openai.com/v1/responses").mock(side_effect=[
        httpx.Response(429, headers={"retry-after": "60"}),
        httpx.Response(200, json={"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text", "text":
                '{"long_description_es":"Texto nuevo","long_description_en":"New English"}'}]},
        ]}),
    ])
    client = AppDescriptionLLMClient(
        settings,
        rate_limiter=NoopRateLimiter(),
        cooldowns=cooldowns,
    )

    with pytest.raises(LLMGenerationError, match="http_429"):
        await client.generate({"name": "First"})
    assert client.cooldown_remaining() == 60
    with pytest.raises(LLMGenerationError, match="llm_models_cooling_down"):
        await client.generate({"name": "Second"})
    assert route.call_count == 1
    clock.advance(60)
    assert client.cooldown_remaining() == 0
    result = await client.generate({"name": "Third"})
    assert result.provider == "openai"
    assert route.call_count == 2


def test_reset_header_duration_supports_compound_units() -> None:
    assert parse_duration_seconds("1h2m3.5s") == 3723.5
    assert cooldown_from_headers(
        {"Retry-After": "60", "X-RateLimit-Reset-Requests": "2m"},
        default_seconds=30,
    ) == 120


@pytest.mark.asyncio
async def test_enricher_marks_invalid_llm_response_as_failed() -> None:
    """Comprueba el escenario `enricher_marks_invalid_llm_response_as_failed`.
    """
    class BadLLM:
        """Agrupa los escenarios de prueba de `BadLLM`.
        """
        def has_provider(self) -> bool:
            """Prepara el recurso
            `test_enricher_marks_invalid_llm_response_as_failed.BadLLM.has_provider` usado por
            las pruebas para aislar el escenario `test enricher marks invalid llm response as
            failed.BadLLM.has provider` y conservar sus datos de entrada.
            """
            return True

        async def generate(self, _evidence):
            """Ejecuta `generate` dentro de `BadLLM`.

            Args:
                _evidence (Any): Valor de `_evidence` utilizado por la operación.

            Throws:
                LLMGenerationError: Si no puede completarse la operación bajo las condiciones
                    requeridas.
            """
            raise LLMGenerationError("invalid_json", "openai", "test-model")

    class FakeCatalog:
        """Agrupa los escenarios de prueba de `FakeCatalog`.
        """
        def __init__(self) -> None:
            """Inicializa una instancia de `FakeCatalog`.
            """
            self.app = make_app(official_url=None)

            self.failed = []


        async def apps_for_description_enrichment(self, _software_app_ids=None):
            """Ejecuta `apps_for_description_enrichment` dentro de `FakeCatalog`.

            Args:
                _software_app_ids (Any): Colección de identificadores de `_software_app`.
            """
            return [self.app]

        async def save_long_description(self, **_kwargs):
            """Guarda la operación `long_description`.

            Args:
                **_kwargs (Any): Valor de `_kwargs` utilizado por la operación.

            Throws:
                AssertionError: Si no puede completarse la operación bajo las condiciones
                    requeridas.
            """
            raise AssertionError("invalid responses must not be saved")

        async def mark_long_description_failed(self, **kwargs):
            """Marca la operación `long_description_failed`.

            Args:
                **kwargs (Any): Valor de `kwargs` utilizado por la operación.
            """
            self.failed.append(kwargs)

    class FakeLogs:
        """Agrupa los escenarios de prueba de `FakeLogs`.
        """
        def __init__(self) -> None:
            """Inicializa una instancia de `FakeLogs`.
            """
            self.entries = []


        async def add(self, **kwargs):
            """Ejecuta `add` dentro de `FakeLogs`.

            Args:
                **kwargs (Any): Valor de `kwargs` utilizado por la operación.
            """
            self.entries.append(kwargs)

    catalog = FakeCatalog()
    logs = FakeLogs()
    enriched = await AppDescriptionEnricher(
        Settings(llm_max_apps_per_run=1),
        catalog,
        logs,
        llm=BadLLM(),
    ).enrich_pending()

    assert enriched == 0
    assert catalog.failed[0]["error"] == "invalid_json"
    assert logs.entries[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_enricher_treats_zero_max_apps_as_unlimited() -> None:
    """Comprueba el escenario `enricher_treats_zero_max_apps_as_unlimited`.
    """
    class GoodLLM:
        """Agrupa los escenarios de prueba de `GoodLLM`.
        """
        def has_provider(self) -> bool:
            """Prepara el recurso
            `test_enricher_treats_zero_max_apps_as_unlimited.GoodLLM.has_provider` usado por
            las pruebas para aislar el escenario `test enricher treats zero max apps as
            unlimited.GoodLLM.has provider` y conservar sus datos de entrada.
            """
            return True

        async def generate(self, _evidence):
            """Ejecuta `generate` dentro de `GoodLLM`.

            Args:
                _evidence (Any): Valor de `_evidence` utilizado por la operación.
            """
            return GeneratedDescription(
                description="Descripcion larga generada por IA para pruebas.",
                description_en="Long AI generated description for tests.",
                language="es",
                provider="openai",
                model="test-model",
            )

    class FakeCatalog:
        """Agrupa los escenarios de prueba de `FakeCatalog`.
        """
        def __init__(self) -> None:
            """Inicializa una instancia de `FakeCatalog`.
            """
            self.apps = [
                make_app(winstall_id=f"Vendor.App{i}", name=f"Vendor App {i}", official_url=None)
                for i in range(3)
            ]

            self.saved = []


        async def apps_for_description_enrichment(self, _software_app_ids=None):
            """Ejecuta `apps_for_description_enrichment` dentro de `FakeCatalog`.

            Args:
                _software_app_ids (Any): Colección de identificadores de `_software_app`.
            """
            return self.apps

        async def save_long_description(self, **kwargs):
            """Guarda la operación `long_description`.

            Args:
                **kwargs (Any): Valor de `kwargs` utilizado por la operación.
            """
            self.saved.append(kwargs)

        async def mark_long_description_failed(self, **_kwargs):
            """Marca la operación `long_description_failed`.

            Args:
                **_kwargs (Any): Valor de `_kwargs` utilizado por la operación.

            Throws:
                AssertionError: Si no puede completarse la operación bajo las condiciones
                    requeridas.
            """
            raise AssertionError("valid responses must not be marked failed")

    class FakeLogs:
        """Agrupa los escenarios de prueba de `FakeLogs`.
        """
        async def add(self, **_kwargs):
            """Ejecuta `add` dentro de `FakeLogs`.

            Args:
                **_kwargs (Any): Valor de `_kwargs` utilizado por la operación.
            """
            return None

    catalog = FakeCatalog()
    enriched = await AppDescriptionEnricher(
        Settings(llm_max_apps_per_run=0),
        catalog,
        FakeLogs(),
        llm=GoodLLM(),
    ).enrich_pending()

    assert enriched == 3
    assert len(catalog.saved) == 3
    assert all(item["description_en"] == "Long AI generated description for tests."
               for item in catalog.saved)


@pytest.mark.asyncio
async def test_enrich_app_releases_database_before_calling_llm() -> None:
    """La petición externa no mantiene ocupada la conexión del catálogo."""
    events: list[str] = []

    class GoodLLM:
        def has_provider(self) -> bool:
            return True

        async def generate(self, _evidence):
            events.append("llm")
            return GeneratedDescription(
                description="Descripción generada sin retener la conexión SQL.",
                description_en="Description generated after releasing the SQL connection.",
                language="es",
                provider="openai",
                model="test-model",
            )

    class FakeCatalog:
        def __init__(self) -> None:
            self.app = make_app(official_url=None)

        async def apps_for_description_enrichment(self, _software_app_ids=None):
            return [self.app]

        async def save_long_description(self, **_kwargs):
            events.append("save")

        async def mark_long_description_failed(self, **_kwargs):
            raise AssertionError("valid responses must not be marked failed")

    class FakeLogs:
        async def add(self, **_kwargs):
            events.append("log")

    async def release_database_connection() -> None:
        events.append("release")

    result = await AppDescriptionEnricher(
        Settings(),
        FakeCatalog(),
        FakeLogs(),
        llm=GoodLLM(),
    ).enrich_app(
        uuid4(),
        release_database_connection=release_database_connection,
    )

    assert result.status == "completed"
    assert events == ["release", "llm", "save", "log"]
