"""Crea únicamente los archivos de entorno ausentes, sin dependencias externas."""
from __future__ import annotations

import base64
import os
import secrets
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INBOX_USER = "NOTIFICATION_SERVICE_INBOX_USERNAME"
NOTIFICATIONS = "services/notification-service/.env"
USERS = (
    "MYSQL_USER", "POSTGRES_USER", "RABBITMQ_DEFAULT_USER", "MINIO_ROOT_USER",
    "MINIO_CORE_ACCESS_KEY", "MINIO_WORKER_ACCESS_KEY", INBOX_USER,
)
PASSWORDS = (
    "MYSQL_ROOT_PASSWORD", "MYSQL_PASSWORD", "POSTGRES_PASSWORD", "RABBITMQ_DEFAULT_PASS",
    "MINIO_ROOT_PASSWORD", "MINIO_CORE_SECRET_KEY", "MINIO_WORKER_SECRET_KEY",
)
TOKENS = (
    "CORE_API_DOWNLOAD_OWNER_SECRET", "NOTIFICATION_TOKEN_ENCRYPTION_KEY",
    "SCRAPER_INTERNAL_SERVICE_TOKEN", "SCRAPER_URL_PROTECTION_SECRET",
)

# En desarrollo Compose inyecta las credenciales de la raíz en cada contenedor.
# GHCR lee también los ajustes de los servicios desde el archivo raíz.
GLOBAL = {
    "APP_PUBLIC_BASE_URL": "http://localhost:3000",
    "CORE_API_ADMIN_EMAIL": "admin@batch-downloader.local",
    "CORE_API_ADMIN_PASSWORD": "",
    "CORE_API_ADMIN_USERNAME": "admin",
    "CORE_API_HOST_PORT": "8081",
    "DOWNLOAD_WORKER_HOST_PORT": "8084",
    "GHCR_IMAGE_PREFIX": "batch-downloader",
    "GHCR_OWNER": "joseleelsuper",
    "GHCR_REGISTRY": "ghcr.io",
    "MINIO_API_HOST_PORT": "9000",
    "MINIO_CONSOLE_HOST_PORT": "9001",
    "MINIO_ENDPOINT": "http://minio:9000",
    "MINIO_PROMETHEUS_AUTH_TYPE": "public",
    "MINIO_STALE_UPLOADS_CLEANUP_INTERVAL": "1h",
    "MINIO_STALE_UPLOADS_EXPIRY": "24h",
    "MINIO_ZIP_BUCKET": "zips",
    "MINIO_ZIP_QUOTA": "10GB",
    "MYSQL_DATABASE": "batch_downloader",
    "MYSQL_HOST_PORT": "3306",
    "NOTIFICATION_SERVICE_HOST_PORT": "8083",
    "POSTGRES_DB": "batch_downloader_semantic",
    "POSTGRES_HOST_PORT": "5432",
    "RABBITMQ_COMMAND_EXCHANGE": "batch.commands.v1",
    "RABBITMQ_EVENT_EXCHANGE": "batch.events.v1",
    "RABBITMQ_HOST": "rabbitmq",
    "RABBITMQ_HOST_PORT": "5672",
    "RABBITMQ_MANAGEMENT_HOST_PORT": "15672",
    "RABBITMQ_PORT": "5672",
    "RESEND_API_KEY": "",
    "RESEND_FROM_EMAIL": "",
    "SEMANTIC_MODELS_VOLUME_NAME": "batch-downloader_semantic_models",
    "SEMANTIC_SERVICE_HOST_PORT": "8001",
    "TRANSLATION_SERVICE_HOST_PORT": "8085",
    "WEBAPP_HOST_PORT": "3000",
}
SERVICES = {
    "api/scraper/.env": {
        "SCRAPER_ALLOWED_DOWNLOAD_SCHEMES": "[\"https\"]",
        "SCRAPER_APP_NAME": "Batch Downloader Scraper",
        "SCRAPER_CPU_THREAD_WORKERS": "4",
        "SCRAPER_DATABASE_HOST": "mysql",
        "SCRAPER_DATABASE_MAX_OVERFLOW": "2",
        "SCRAPER_DATABASE_POOL_MAX": "4",
        "SCRAPER_DATABASE_POOL_RECYCLE_SECONDS": "1500",
        "SCRAPER_DATABASE_POOL_TIMEOUT_SECONDS": "5",
        "SCRAPER_DATABASE_PORT": "3306",
        "SCRAPER_ICON_MAX_BYTES": "5000000",
        "SCRAPER_LLM_MAX_APPS_PER_RUN": "0",
        "SCRAPER_LLM_MAX_CONCURRENCY": "1",
        "SCRAPER_LLM_OPENAI_API_KEY": "",
        "SCRAPER_LLM_OPENAI_BASE_URL": "https://api.openai.com/v1",
        "SCRAPER_LLM_OPENAI_MODEL": "gpt-6-luna",
        "SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED": "false",
        "SCRAPER_LLM_REQUEST_TIMEOUT_SECONDS": "45",
        "SCRAPER_MANUAL_INSPECTION_MAX_ATTEMPTS": "4",
        "SCRAPER_MANUAL_INSPECTION_TTL_HOURS": "24",
        "SCRAPER_MANUAL_PAGE_MAX_BYTES": "1000000",
        "SCRAPER_MAX_DOWNLOAD_SIZE_BYTES": "4000000000",
        "SCRAPER_MAX_REDIRECTS": "5",
        "SCRAPER_PLAYWRIGHT_TIMEOUT_MS": "15000",
        "SCRAPER_REQUEST_TIMEOUT_SECONDS": "20",
        "SCRAPER_RUN_ON_STARTUP": "false",
        "SCRAPER_SCHEDULER_DATABASE_MAX_OVERFLOW": "4",
        "SCRAPER_SCHEDULER_DATABASE_POOL_MAX": "8",
        "SCRAPER_SCHEDULER_HOUR": "3",
        "SCRAPER_SCHEDULER_MINUTE": "0",
        "SCRAPER_SCHEDULER_TIMEZONE": "Europe/Madrid",
        "SCRAPER_SCRAPE_APP_TIMEOUT_SECONDS": "90",
        "SCRAPER_SCRAPE_CONCURRENCY": "6",
        "SCRAPER_SCRAPE_MAX_APPS": "0",
        "SCRAPER_SO_FILTER_CONCURRENCY": "2",
        "SCRAPER_SO_FILTER_MAX_ATTEMPTS": "4",
        "SCRAPER_WINSTALL_API_BASE_URL": "https://api.winstall.app",
        "SCRAPER_WINSTALL_BASE_URL": "https://winstall.app",
        "SCRAPER_WORKER_FAILURE_THRESHOLD": "3",
        "SCRAPER_WORKER_HEARTBEAT_INTERVAL_SECONDS": "10",
        "SCRAPER_WORKER_HEARTBEAT_STALE_SECONDS": "45",
    },
    "services/core-api/.env": {
        "CORE_API_AUDIT_RETENTION": "24h",
        "CORE_API_AUTH_HASH_CONCURRENCY": "2",
        "CORE_API_AUTH_HASH_QUEUE": "20",
        "CORE_API_AUTH_HASH_WAIT": "2s",
        "CORE_API_AUTH_LOGIN_MAX_PER_MINUTE": "10",
        "CORE_API_AUTH_MAGIC_LINK_MAX_PER_EMAIL_HOUR": "3",
        "CORE_API_AUTH_MAGIC_LINK_MAX_PER_IP_HOUR": "20",
        "CORE_API_BCRYPT_STRENGTH": "12",
        "CORE_API_CATALOG_CACHE_MAXIMUM_SIZE": "512",
        "CORE_API_CATALOG_CACHE_TTL": "15s",
        "CORE_API_COOKIE_SECURE": "false",
        "CORE_API_DB_POOL_MAX": "5",
        "CORE_API_DB_POOL_MIN": "2",
        "CORE_API_DB_POOL_TIMEOUT": "2000",
        "CORE_API_DOWNLOAD_EVENTS_QUEUE": "core-api.download.events.v1",
        "CORE_API_DOWNLOAD_WORKER_URL": "http://download-worker:8080",
        "CORE_API_MAGIC_LINK_PENDING_CLEANUP_INTERVAL": "1m",
        "CORE_API_MAGIC_LINK_TTL": "15m",
        "CORE_API_MESSAGE_RETENTION": "24h",
        "CORE_API_OUTBOX_CLAIM_LEASE": "5m",
        "CORE_API_OUTBOX_CONFIRM_TIMEOUT": "2s",
        "CORE_API_OUTBOX_DELAY": "1s",
        "CORE_API_REQUIRE_HTTPS": "false",
        "CORE_API_RETENTION_INTERVAL": "1m",
        "CORE_API_SCRAPER_API_URL": "http://scraper-api:8000",
        "CORE_API_SEMANTIC_REQUEST_TIMEOUT": "3s",
        "CORE_API_SEMANTIC_SERVICE_URL": "http://semantic-service:8000",
        "CORE_API_SERVER_PORT": "8080",
        "CORE_API_SESSION_TIMEOUT": "8h",
        "DOWNLOAD_ANONYMOUS_MAX_CREATES_PER_HOUR": "10",
        "DOWNLOAD_ANONYMOUS_MAX_CREATES_PER_IP_HOUR": "30",
        "DOWNLOAD_MAX_APPS": "100",
        "DOWNLOAD_SSE_HEARTBEAT": "20s",
        "DOWNLOAD_ZIP_RETENTION": "6h",
    },
    "services/download-worker/.env": {
        "DOWNLOAD_WORKER_ARTIFACT_RETENTION": "6h",
        "DOWNLOAD_WORKER_CANCELLATION_CONCURRENCY": "2",
        "DOWNLOAD_WORKER_CANCELLATION_QUEUE": "download-worker.download.job.cancel-requested.v1",
        "DOWNLOAD_WORKER_CANCELLATION_ROUTING_KEY": "download.job.cancel-requested",
        "DOWNLOAD_WORKER_CAPACITY_WAIT_DELAY": "30s",
        "DOWNLOAD_WORKER_CAPACITY_WAIT_QUEUE": "download-worker.download.job.capacity-wait.v1",
        "DOWNLOAD_WORKER_COMMAND_EXCHANGE": "batch.commands.v1",
        "DOWNLOAD_WORKER_CONNECT_TIMEOUT": "10s",
        "DOWNLOAD_WORKER_CORE_API_TIMEOUT": "10s",
        "DOWNLOAD_WORKER_CORE_API_URL": "http://core-api:8080",
        "DOWNLOAD_WORKER_DB_POOL_TIMEOUT": "10000",
        "DOWNLOAD_WORKER_DLQ": "download-worker.download.job.requested.v1.dlq",
        "DOWNLOAD_WORKER_DLX": "batch.dead-letter.v1",
        "DOWNLOAD_WORKER_EVENT_EXCHANGE": "batch.events.v1",
        "DOWNLOAD_WORKER_HEARTBEAT_INTERVAL": "10s",
        "DOWNLOAD_WORKER_HEARTBEAT_STALE_AFTER": "1m",
        "DOWNLOAD_WORKER_INBOX_LEASE": "30m",
        "DOWNLOAD_WORKER_INPUT_QUEUE": "download-worker.download.job.requested.v1",
        "DOWNLOAD_WORKER_INPUT_ROUTING_KEY": "download.job.requested",
        "DOWNLOAD_WORKER_LINUX_INSTALLER_ENABLED": "true",
        "DOWNLOAD_WORKER_MAX_FILE_SIZE": "4GB",
        "DOWNLOAD_WORKER_MAX_ITEMS": "100",
        "DOWNLOAD_WORKER_MAX_REDIRECTS": "5",
        "DOWNLOAD_WORKER_MESSAGE_RETENTION": "24h",
        "DOWNLOAD_WORKER_MIN_FREE_SPACE": "8GB",
        "DOWNLOAD_WORKER_MULTIPART_PART_SIZE": "16MB",
        "DOWNLOAD_WORKER_PACKAGING_CONCURRENCY": "2",
        "DOWNLOAD_WORKER_PER_JOB_CONCURRENCY": "2",
        "DOWNLOAD_WORKER_REQUEST_TIMEOUT": "15m",
        "DOWNLOAD_WORKER_RETENTION_INTERVAL": "1m",
        "DOWNLOAD_WORKER_RETRY_ATTEMPTS": "3",
        "DOWNLOAD_WORKER_RETRY_INITIAL_INTERVAL": "1s",
        "DOWNLOAD_WORKER_RETRY_MAX_INTERVAL": "10s",
        "DOWNLOAD_WORKER_RETRY_MULTIPLIER": "2.0",
        "DOWNLOAD_WORKER_SERVER_PORT": "8080",
        "DOWNLOAD_WORKER_SOURCE_RESOLVER_TIMEOUT": "10s",
        "DOWNLOAD_WORKER_SOURCE_RESOLVER_URL": "http://scraper-api:8000",
        "DOWNLOAD_WORKER_TEMP_DIRECTORY": "/tmp/batch-downloader",
        "DOWNLOAD_WORKER_ZIP_LEVEL": "0",
    },
    "services/notification-service/.env": {
        "NOTIFICATION_RETRY_INITIAL_INTERVAL": "1s",
        "NOTIFICATION_RETRY_MAX_ATTEMPTS": "3",
        "NOTIFICATION_RETRY_MAX_INTERVAL": "10s",
        "NOTIFICATION_RETRY_MULTIPLIER": "2",
        "NOTIFICATION_SERVICE_HEARTBEAT_INTERVAL": "10s",
        "NOTIFICATION_SERVICE_HEARTBEAT_STALE_AFTER": "1m",
        "NOTIFICATION_SERVICE_INBOX_LEASE_DURATION": "PT5M",
        "NOTIFICATION_SERVICE_INBOX_URL": "jdbc:h2:file:/app/data/notification-inbox;DB_CLOSE_ON_EXIT=FALSE",
        "NOTIFICATION_SERVICE_MESSAGE_RETENTION": "24h",
        "NOTIFICATION_SERVICE_RESEND_BASE_URL": "https://api.resend.com",
        "NOTIFICATION_SERVICE_RESEND_CONNECT_TIMEOUT": "2s",
        "NOTIFICATION_SERVICE_RESEND_REQUEST_TIMEOUT": "10s",
        "NOTIFICATION_SERVICE_RETENTION_INTERVAL": "1m",
        "NOTIFICATION_SERVICE_SERVER_PORT": "8080",
        "NOTIFICATION_SERVICE_TRANSLATION_CACHE_TTL": "5m",
        "NOTIFICATION_SERVICE_TRANSLATION_CONNECT_TIMEOUT": "2s",
        "NOTIFICATION_SERVICE_TRANSLATION_FALLBACK_LOCALE": "es",
        "NOTIFICATION_SERVICE_TRANSLATION_REQUEST_TIMEOUT": "5s",
        "NOTIFICATION_SERVICE_TRANSLATION_URL": "http://translation-service:8080",
    },
    "services/semantic-service/.env": {
        "SEMANTIC_API_DB_POOL_MAX": "3",
        "SEMANTIC_API_DB_POOL_MIN": "1",
        "SEMANTIC_BACKGROUND_END_HOUR": "7",
        "SEMANTIC_BACKGROUND_START_HOUR": "1",
        "SEMANTIC_BACKGROUND_TIMEZONE": "Europe/Madrid",
        "SEMANTIC_CANDIDATE_LIMIT": "20000",
        "SEMANTIC_CORE_API_URL": "http://core-api:8080",
        "SEMANTIC_DATABASE_HOST": "postgres",
        "SEMANTIC_DATABASE_PORT": "5432",
        "SEMANTIC_DATABASE_ROLE": "api",
        "SEMANTIC_DB_POOL_MAX_LIFETIME_SECONDS": "1500",
        "SEMANTIC_DB_POOL_TIMEOUT_SECONDS": "2",
        "SEMANTIC_DEVICE": "cpu",
        "SEMANTIC_INDEXER_DATABASE_ROLE": "indexer",
        "SEMANTIC_INDEXER_DB_POOL_MAX": "1",
        "SEMANTIC_INDEXER_DB_POOL_MIN": "0",
        "SEMANTIC_INDEX_BATCH_SIZE": "32",
        "SEMANTIC_INDEX_INTERVAL_SECONDS": "300",
        "SEMANTIC_INDEX_LEASE_SECONDS": "900",
        "SEMANTIC_MODEL_DIR": "/models/current",
        "SEMANTIC_MODEL_MANIFEST_NAME": "batch-model.json",
        "SEMANTIC_MODEL_RUNTIME_CACHE_DIR": "/models/runtime-cache",
        "SEMANTIC_SCRAPER_API_URL": "http://scraper-api:8000",
        "SEMANTIC_SEARCH_CAPACITY_WAIT_SECONDS": "2",
        "SEMANTIC_SEARCH_CONCURRENCY": "2",
        "SEMANTIC_SEARCH_TIMEOUT_SECONDS": "3",
        "SEMANTIC_WORKER_FAILURE_THRESHOLD": "3",
        "SEMANTIC_WORKER_HEARTBEAT_INTERVAL_SECONDS": "10",
        "SEMANTIC_WORKER_HEARTBEAT_STALE_SECONDS": "45",
    },
    "services/translation-service/.env": {
        "TRANSLATION_SERVICE_CACHE_MAX_AGE": "PT1H",
        "TRANSLATION_SERVICE_LOCALES_PATH": "/app/locales",
        "TRANSLATION_SERVICE_SERVER_PORT": "8080",
    },
    "services/webapp/src/main/resources/frontend/.env": {
        "VITE_API_BASE_URL": "",
    },
}

# GHCR distingue las instancias de una misma imagen mediante estas claves.
GLOBAL_NAMES = {
    "SCRAPER_DATABASE_POOL_MAX": "SCRAPER_API_SCRAPER_DATABASE_POOL_MAX",
    "SCRAPER_DATABASE_MAX_OVERFLOW": "SCRAPER_API_SCRAPER_DATABASE_MAX_OVERFLOW",
    "SCRAPER_SCHEDULER_DATABASE_POOL_MAX": "SCRAPER_SCHEDULER_SCRAPER_DATABASE_POOL_MAX",
    "SCRAPER_SCHEDULER_DATABASE_MAX_OVERFLOW": "SCRAPER_SCHEDULER_SCRAPER_DATABASE_MAX_OVERFLOW",
    "SEMANTIC_DATABASE_ROLE": "SEMANTIC_SERVICE_SEMANTIC_DATABASE_ROLE",
    "SEMANTIC_INDEXER_DATABASE_ROLE": "SEMANTIC_INDEXER_SEMANTIC_DATABASE_ROLE",
}
# Una configuración parcial puede tener valores compartidos bajo su nombre interno.
CREDENTIAL_NAMES = {
    "SCRAPER_DATABASE_USERNAME": "MYSQL_USER",
    "SCRAPER_DATABASE_PASSWORD": "MYSQL_PASSWORD",
    "SEMANTIC_DATABASE_USERNAME": "POSTGRES_USER",
    "SEMANTIC_DATABASE_PASSWORD": "POSTGRES_PASSWORD",
    "SEMANTIC_INTERNAL_SERVICE_TOKEN": "SCRAPER_INTERNAL_SERVICE_TOKEN",
}


def image_tag(root: Path) -> str:
    """En un checkout etiquetado selecciona la imagen publicada para ese commit."""
    if not (root / ".git").exists():
        return "main"
    git = ["git", "-C", str(root)]
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    tags = subprocess.check_output(
        [*git, "tag", "--points-at", commit, "--list", "v*.*.*"], text=True,
    )
    return f"sha-{commit}" if tags.strip() else "main"


def credentials(path: Path) -> dict[str, str]:
    """Recupera solo credenciales compartidas, sin ejecutar ni expandir el archivo."""
    if not path.is_file() or path.is_symlink():
        return {}
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().removeprefix("export ").partition("=")
        name = CREDENTIAL_NAMES.get(key.strip(), key.strip())
        if sep and name in USERS + PASSWORDS + TOKENS and value.strip():
            result[name] = value.strip()
    return result


def global_settings(root: Path) -> dict[str, str]:
    settings = dict(GLOBAL, GHCR_IMAGE_TAG=image_tag(root))
    for relative, defaults in SERVICES.items():
        for key, value in defaults.items():
            if key != "VITE_API_BASE_URL":
                settings[GLOBAL_NAMES.get(key, key)] = value
        for key, value in credentials(root / relative).items():
            if key in settings and settings[key] != value:
                raise ValueError(f"Hay valores distintos de {key}. Recupera el .env raíz.")
            settings[key] = value

    for key in USERS:
        if key not in settings:
            settings[key] = "bd_" + secrets.token_hex(8)
    for key in PASSWORDS:
        if key not in settings:
            settings[key] = secrets.token_hex(20)
    for key in TOKENS:
        if key not in settings:
            settings[key] = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    return settings


def write_new(path: Path, values: dict[str, str]) -> None:
    """Creación exclusiva con permisos de propietario en sistemas POSIX."""
    def private_file(name: str, flags: int) -> int:
        return os.open(name, flags, 0o600)

    with open(path, "x", encoding="utf-8", newline="\n", opener=private_file) as out:
        out.write("# Batch Downloader. Configuración de esta instalación. No publicar.\n")
        for key in sorted(values):
            value = values[key]
            if key in {"SCRAPER_APP_NAME", "SCRAPER_ALLOWED_DOWNLOAD_SCHEMES",
                       "NOTIFICATION_SERVICE_INBOX_URL"}:
                value = f"'{value}'"
            out.write(f"{key}={value}\n")


def initialize(root: Path = ROOT) -> None:
    """La raíz es la única fuente de usuarios, claves de servicio y secretos compartidos."""
    main = root / ".env"
    if not os.path.lexists(main):
        write_new(main, global_settings(root))
        print("Creado .env")

    for relative, defaults in SERVICES.items():
        path = root / relative
        if os.path.lexists(path):
            continue
        values = defaults.copy()
        if relative == NOTIFICATIONS:
            # H2 abre un archivo ya inicializado con el mismo usuario que GHCR.
            values[INBOX_USER] = credentials(main).get(INBOX_USER, "sa")
        write_new(path, values)
        print(f"Creado {relative}")


if __name__ == "__main__":
    try:
        initialize()
    except UnicodeError:
        raise SystemExit("Comprueba la codificación UTF-8 de los archivos de entorno.") from None
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"No se pudo completar la configuración: {error}") from None
