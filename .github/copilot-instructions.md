# Guía para agentes de Batch Downloader

Crea ramas desde `development` y dirige los PR a esa rama. Promueve `development` a `main` solo por PR a petición del usuario. En `main`, la [publicación en GHCR](workflows/publish-ghcr.yml) activa el [despliegue](workflows/deploy-production.yml) si tiene éxito.

## Arranque desde la raíz

- `./scripts/init-env.ps1` o `sh scripts/init-env.sh` invocan [init_env.py](../scripts/init_env.py). Solo crean los `.env` ausentes. Si falta el `.env` raíz de una instalación con datos, restaura la copia antes de generar credenciales.
- Conecta cada nueva variable del generador en el Compose del servicio incluido por `docker-compose.yml` y en `docker-compose.ghcr.yml`. Actualiza los `.env` existentes por separado.
- Comprueba la paridad con `python scripts/compose_health.py validate --env-file .env`. Tras `docker compose up --build`, diagnostica las descargas con `python scripts/compose_health.py status --require downloads`.

## Servicios y contratos

- React está en `services/webapp/src/main/resources/frontend`. Vite (`:5173`) envía `/api` a Core (`:8081`). [Nginx](../services/webapp/nginx.conf) deriva `/api/v1/locales/` a Translation y desactiva el búfer para SSE y ZIP.
- Usa `src/api/http/client.ts` (`requestJson`) para sesión, CSRF y errores. `BATCH_DOWNLOAD_OWNER` es la cookie HttpOnly del propietario anónimo. Reserva `/internal/v1/` y `X-Internal-Service-Token` para servicios.
- Sincroniza [OpenAPI](../shared/contracts/openapi/batch-downloader-api.yaml), controladores y clientes de `src/api/`. El contrato `batch-downloader-ai-api.json` es de lectura anónima. [test_http_contract.py](../scripts/quality/tests/test_http_contract.py) compara rutas, roles y CSRF.
- En Core (Spring Boot) respeta [ArchitectureRulesTest](../services/core-api/src/test/java/es/ubu/batchdownloader/architecture/ArchitectureRulesTest.java). En `downloads` e `identity` mantén el dominio sin frameworks y usa puertos desde la aplicación sin importar adaptadores.
- Al cambiar RabbitMQ sincroniza [AsyncAPI](../shared/contracts/asyncapi/messaging.yaml), `shared/contracts/schemas/`, productores y consumidores. Conserva `eventId`, `schemaVersion`, `correlationId` y la deduplicación del inbox.
- `USER` accede por enlace y `ADMIN` con contraseña. Core usa `NotificationTokenEnvelope` de `shared/java-contracts` en `notification.email.requested`. Notification solo envía `MAGIC_LINK` por Resend.
- Edita las [traducciones](../services/translation-service/locales/README.md) en `template/`, `es/` y `en/` con archivos homónimos y claves idénticas, sin duplicados entre páginas. Vite usa `@batch-locales` y Maven genera `target/compiled-locales`.

## Catálogo y búsqueda

- MySQL es la fuente de verdad. [Alembic](../api/scraper/alembic/versions) mantiene catálogo y colas. Flyway separa [identidad, bundles, trabajos y outbox](../services/core-api/src/main/resources/db/migration) del [inbox del worker](../services/download-worker/src/main/resources/db/worker-migration). Crea índices donde se define la columna.
- El scraper guarda `DATETIME` en UTC sin zona ([utc_now](../api/scraper/app/core/time.py)). Al leer `lease_expires_at` en Core, sigue `AdminAppRepository` y compara `LocalDateTime` con el reloj en UTC.
- Mantén `scraper-scheduler` separado de FastAPI para evitar trabajos duplicados por réplica. En `api/scraper/app/scraper/` reutiliza `WinstallClient`, `safe_http.py` y `DownloadValidator`.
- En [inspecciones](../api/scraper/README.md) cifra URLs y encola IDs. `apply` revalida el artefacto y `expectedAppVersion` antes de guardar en una transacción. No registres URLs firmadas o finales, tokens, cookies, binarios ni contenido del LLM.
- Los triggers mantienen `catalog_status` y `catalog_counters`. `unresolved` agrupa `review` y `missing`. `pending` es interno. `CatalogFilterSql` combina `operatingSystems` con OR. Prueba los triggers con `test_catalog_projection_mysql.py`.
- PostgreSQL/pgvector es reconstruible. En `services/semantic-service/app/`, `indexer.py` sincroniza apps del scraper y `bundle_indexer.py` sincroniza bundles de Core. [ModelLibrary](../services/semantic-service/app/model_library.py) exige reindexar ambas colecciones al activar otro modelo.
- Carga solo modelos locales con `batch-model.json`, safetensors y `trust_remote_code=False`. Añade SQL en `services/semantic-service/migrations/`. `app/database.py` verifica el checksum de las migraciones ya aplicadas.
- Conserva resultados semánticos con cobertura parcial. `SemanticSearchClient` usa búsqueda léxica ante indisponibilidad o truncamiento. Resuelve candidatos antes de llamar a `BundleCatalogRepository`. MySQL filtra, ordena y pagina.

## Seguimiento de una descarga

- `POST /api/v1/download-jobs` devuelve `202` incluso en espera. `DownloadStorageCoordinator` reserva espacio en FIFO estricto dentro de 10 GiB globales. Tras confirmar la reserva y el outbox, `OutboxDispatcher` publica en RabbitMQ.
- Respeta `sourceRef` individual y `sourceSelections` por aplicación. Una fuente exacta ausente produce `selected_source_unavailable`. `DownloadResolutionService` pide al scraper revalidar las fuentes. Los `.url` manuales requieren página oficial HTTPS pública.
- El [worker](../services/download-worker/README.md) empaqueta el ZIP, lo sube a MinIO y persiste el resultado antes del ACK. Las réplicas comparten `.worker-execution.lock`. Core libera la reserva restante al confirmar la limpieza de temporales, objetos y cargas multipart.
- Core sirve el ZIP por `/file` (`200/206`) en `READY`, `PARTIAL` o `MANUAL_ONLY`. `src/api/downloads.ts` sigue el progreso por SSE y sondeo de respaldo. Confirma `SAVED` solo tras cerrar el archivo y verificar los bytes.

## Verificación focalizada

- [Quality gate](workflows/quality.yml) elige suites por rutas. `main` puede reutilizar la validación del mismo árbol en PR. Los pushes y ejecuciones manuales de `main` y `development` publican el [mapa del README](../scripts/quality/treemap.py) en `test-results`. En PR revisa el artefacto `tests-treemap`.
- Usa `mvn -B verify` desde la raíz con JDK 25 y Maven 3.9. La [variante Docker](../README.md#tests) usa los scripts de Temurin y eMudhra. Incluye `-am` para compilar `shared/java-contracts` al probar un único caso.
  ```sh
  mvn -B -pl services/core-api -am "-Dtest=DownloadJobServiceTest#createsPartialAnonymousJobWithOmittedItem" "-Dsurefire.failIfNoSpecifiedTests=false" test
  ```
- Con Python 3.14 usa `pip install -r api/scraper/requirements-dev.txt` y `pip install -e "./services/semantic-service[test]"`. Ejecuta `python -m pytest -q` por separado en cada servicio porque ambos importan `app`. Testcontainers requiere Docker para MySQL y pgvector.
- En el frontend con Node 24 ejecuta `npm ci`, `npm run lint`, `npm run test:coverage` y `npm run build`. El build comprueba tipos y tamaño del paquete inicial.
- `npm run test:accessibility-keyboard` simula la API. `npm run test:download-flow` usa Chromium y Compose aislado. Define `DOWNLOAD_FLOW_REPLICAS=2` para probar la recuperación entre réplicas.
- Desde la raíz ejecuta `python -m unittest discover -s scripts/quality/tests -v` con JDK y PyYAML. Para Compose y despliegue sustituye el directorio por `scripts/tests` o `scripts/deployment/tests`.
- Ejecuta `npm ci --prefix scripts/quality --ignore-scripts` y `npm --prefix scripts/quality run validate:asyncapi`. El job `contracts` valida ambos OpenAPI con Redocly.
