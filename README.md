# Batch-Downloader

⠀⠀⠀
<div align="center">
    <img src="./assets/BatchDownloaderI.png" alt="Batch Downloader" width="400px"/>
</div>
⠀⠀⠀

Descarga y empaqueta varios instaladores en un solo trabajo.

> [!Important]
> Se utiliza Java 25 LTS (Temurin 25.0.5.1+2) para aplicar el [CSPU de noviembre de 2026](https://www.oracle.com/security-alerts/cspunov2026.html) y la [mitigación de eMudhra](https://ops.java/emudhra), ampliada el 24/10/2026 para [CVE-2026-114820](https://www.oracle.com/security-alerts/alert-cve-2026-114820.html)

## Índice

- [Inicio rápido](#inicio-rápido)
- [Tests](#tests)
- [Endpoints](#endpoints)
- [Variables de entorno](#variables-de-entorno)
- [Estados de los jobs](#estados-de-los-jobs)
- [Seguridad y accesibilidad](#seguridad-y-accesibilidad)
- [Licencia](#licencia)
- [Personas](#personas)

## Inicio rápido

Clona el repositorio y entra en la carpeta del proyecto.

```sh
git clone https://github.com/Joseleelsuper/Batch-Downloader.git
cd Batch-Downloader
```

Necesitas Python 3.9 o posterior para inicializar los archivos de entorno y Docker con Compose para arrancar los servicios. Ejecuta uno de los dos comandos desde la raíz del proyecto.

**Windows (PowerShell)**

```powershell
.\scripts\init-env.ps1
```

**Linux y macOS**

```sh
sh ./scripts/init-env.sh
```

Ambos comandos ejecutan [el mismo generador](scripts/init_env.py), que crea el `.env` raíz y los siete archivos de servicio que falten. Los archivos existentes se conservan. Una instalación nueva recibe usuarios técnicos y contraseñas aleatorios para MySQL, PostgreSQL, RabbitMQ y MinIO, además de un usuario para el archivo privado de H2 y secretos independientes para los servicios. Compose distribuye las credenciales compartidas desde la raíz. Los puertos, las bases de datos y el bucket de MinIO mantienen sus nombres y valores previstos.

La administración es opcional. Para habilitarla, configura `CORE_API_ADMIN_PASSWORD` en el archivo raíz antes del arranque. Las claves de OpenAI y Resend se dejan vacías. Guarda los archivos de configuración de forma segura junto con las copias de seguridad. Si pierdes el archivo raíz de una instalación con datos, recupéralo de la copia antes de ejecutar el generador. Las credenciales que solo figuraban en ese archivo no se pueden reconstruir desde los volúmenes.

Arranca el entorno local con Docker Compose.

```sh
docker compose up --build
```

> [!Note]
> Sin el modelo semántico, el servicio de búsqueda semántica no funciona, valga la redundancia.

### Un servicio, BBDD o API

```powershell
# Ver los nombres disponibles
docker compose config --services

# Arrancar un componente y sus dependencias
docker compose up --build --force-recreate core-api
docker compose up --build --force-recreate mysql

# Arrancar un solo contenedor
docker compose up --build --force-recreate --no-deps core-api
```

Sustituye `core-api` por cualquier nombre devuelto por `docker compose config --services`; usa `mysql` o `postgres` para las BBDD y `core-api`, `scraper-api` o `semantic-service` para las API.

## Tests

[![Hierarchical Treemap de las pruebas](https://raw.githubusercontent.com/Joseleelsuper/Batch-Downloader/test-results/tests-treemap.svg)](https://github.com/Joseleelsuper/Batch-Downloader/blob/test-results/tests-treemap.svg)

El área de cada bloque representa el número de pruebas. Dentro de cada componente, las franjas claras identifican áreas funcionales y los espacios en blanco separan archivos. Cada celda corresponde a un caso, incluidas las variantes de las pruebas parametrizadas.


### Todos los tests

> [!Note]
> Los comandos asumen que las dependencias Python y Node ya están instaladas. Maven se ejecuta en Docker para no exigir una instalación local.

```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace maven:3.9.16-eclipse-temurin-25 sh -c 'sh scripts/java/install-temurin.sh && sh scripts/java/distrust-emudhra.sh mvn "$@"' -- -B test
.\.venv\Scripts\python.exe -m pytest -q api/scraper
.\.venv\Scripts\python.exe -m pytest -q services/semantic-service
npm --prefix services/webapp/src/main/resources/frontend test -- --run
python -m unittest discover -s scripts/tests -v
```

### Tests de un servicio

| Servicio | Comando |
| --- | --- |
| Java | `docker run --rm -v "${PWD}:/workspace" -w /workspace maven:3.9.16-eclipse-temurin-25 sh -c 'sh scripts/java/install-temurin.sh && sh scripts/java/distrust-emudhra.sh mvn "$@"' -- -B -pl services/core-api -am test` |
| Scraper | `.\.venv\Scripts\python.exe -m pytest -q api/scraper` |
| Semántico | `.\.venv\Scripts\python.exe -m pytest -q services/semantic-service` |
| Frontend | `npm --prefix services/webapp/src/main/resources/frontend test -- --run` |

En el comando Java, cambia `services/core-api` por `services/download-worker`, `services/notification-service` o `services/translation-service`.

### Un solo test

```powershell
# Java: clase#método
docker run --rm -v "${PWD}:/workspace" -w /workspace maven:3.9.16-eclipse-temurin-25 sh -c 'sh scripts/java/install-temurin.sh && sh scripts/java/distrust-emudhra.sh mvn "$@"' -- -B -pl services/core-api -am "-Dtest=DownloadJobServiceTest#createsPartialAnonymousJobWithOmittedItem" "-Dsurefire.failIfNoSpecifiedTests=false" test

# Python: archivo::test
.\.venv\Scripts\python.exe -m pytest -q "api/scraper/tests/test_internal_routes.py::test_internal_resolution_requires_constant_time_service_token"

# Frontend: archivo y nombre
npm --prefix services/webapp/src/main/resources/frontend test -- --run src/api/domainClients.test.ts -t "maps the anonymous 204 response to null"
```

## Endpoints

### Acceso desde el dominio público

Usa [https://batchdownloader.dev](https://batchdownloader.dev) o, con Compose local, [http://localhost:3000](http://localhost:3000). La web publica todas las rutas de esta sección, incluidas las administrativas. [Nginx](services/webapp/nginx.conf) envía `/api/v1/locales/` a Translation y el resto de `/api/` a Core.

La columna **Permiso** indica qué exige cada operación una vez que llega al servicio.

- **Público** permite llamar sin sesión previa.
- **`USER`** y **`ADMIN`** requieren una sesión con el rol indicado. **Cuenta activa** admite ambos roles.
- **Propietario** exige la sesión de la cuenta que creó el trabajo o, para trabajos anónimos, la cookie `BATCH_DOWNLOAD_OWNER` del navegador que lo creó. Si la identidad no coincide, Core devuelve `404`.

Las operaciones `POST`, `PUT`, `PATCH` y `DELETE` de esta sección requieren además un token CSRF. Esto incluye iniciar y cerrar sesión y crear descargas anónimas. Obtén el token con `GET /api/v1/auth/csrf`, conserva las cookies y envía el valor de `token` en la cabecera indicada por `headerName`.

| Método | Ruta en la web | Permiso | Descripción |
| --- | --- | --- | --- |
| `GET` | [`/healthz`](https://batchdownloader.dev/healthz) | Público | Nginx devuelve una respuesta fija. No comprueba los archivos del frontend ni los servicios. |
| `GET` | [`/openapi.yaml`](https://batchdownloader.dev/openapi.yaml) | Público | [Contrato HTTP versionado](shared/contracts/openapi/batch-downloader-api.yaml). Incluye operaciones con sesión y rutas internas que requieren acceso directo al servicio indicado en `servers`. |
| `GET` | [`/openapi.json`](https://batchdownloader.dev/openapi.json) | Público | Contrato de solo lectura para herramientas de IA. |

El contrato para herramientas de IA está versionado en [`shared/contracts/openapi/batch-downloader-ai-api.json`](shared/contracts/openapi/batch-downloader-ai-api.json) y se sirve en `/openapi.json`. Incluye exclusivamente siete consultas `GET` sin sesión: búsqueda, filtros, estadísticas y detalle de aplicaciones; listado, filtros y detalle de bundles públicos u oficiales. No incluye autenticación, cookies, CSRF, descargas ni operaciones de usuario, administración o servicios internos.

<details>
<summary><strong>API pública y de usuario</strong></summary>

| Método | Ruta | Permiso | Descripción |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Público | Comprueba la salud básica de Core API. |
| `GET` | `/api/v1/auth/csrf` | Público | Entrega el token CSRF para operaciones mutables. |
| `POST` | `/api/v1/auth/magic-link/request` | Público | Solicita un enlace de acceso por correo. |
| `POST` | `/api/v1/auth/magic-link/confirm`, `/api/v1/auth/logout` | Público | Consume el enlace o cierra la sesión. El cierre devuelve `204` aunque no haya sesión previa. |
| `GET` | `/api/v1/auth/me` | Público | Devuelve la sesión actual o `204`. |
| `GET`, `PATCH` | `/api/v1/users/me` | `USER` | Consulta o actualiza el perfil propio. |
| `DELETE` | `/api/v1/users/me` | `USER` | Solicita la eliminación de la cuenta y sus datos. |
| `GET` | `/api/v1/users/me/dashboard`, `/api/v1/users/me/downloads` | `USER` | Consulta el resumen y el historial propios. |
| `GET`, `POST`, `DELETE` | `/api/v1/users/me/bundles` | `USER` | Lista bundles propios, crea uno privado o elimina todos los propios de la visibilidad indicada. |
| `GET`, `POST` | `/api/v1/users/me/bundles/custom-tags` | `USER` | Lista o añade etiquetas compartidas para bundles. |
| `GET`, `PATCH`, `DELETE` | `/api/v1/users/me/bundles/{bundleId}` | `USER` | Consulta, actualiza o elimina un bundle propio. |
| `GET`, `POST` | `/api/v1/users/me/software-requests` | `USER` | Lista las solicitudes propias o propone software para el catálogo. |
| `DELETE` | `/api/v1/users/me/software-requests/{requestId}` | `USER` | Cancela una solicitud propia pendiente. |
| `GET` | `/api/v1/apps`, `/api/v1/apps/stats`, `/api/v1/apps/facets` | Público | Busca aplicaciones y obtiene estadísticas o facetas. |
| `GET` | `/api/v1/apps/{appId}` | Público | Obtiene el detalle de una aplicación. |
| `GET` | `/api/v1/bundles`, `/api/v1/bundles/{bundleId}` | Público | Lista bundles visibles u obtiene uno visible/propio. |
| `GET` | `/api/v1/bundles/catalog/facets` | Público | Etiquetas y creadores compatibles con la búsqueda de bundles. |
| `PUT`, `DELETE` | `/api/v1/bundles/{bundleId}/star` | Cuenta activa | Añade o retira una estrella por cuenta; los privados no admiten votos. |
| `POST` | `/api/v1/download-jobs` | Público | Crea un trabajo y asigna su propietario. |
| `POST` | `/api/v1/download-jobs/linux-preview` | Público | Revisa la compatibilidad y las dependencias de Linux antes de crear un trabajo. |
| `GET`, `DELETE` | `/api/v1/download-jobs/{jobId}` | Propietario | Consulta o cancela un trabajo. |
| `GET` | `/api/v1/download-jobs/{jobId}/events` | Propietario | Emite el progreso por SSE. |
| `GET`, `HEAD` | `/api/v1/download-jobs/{jobId}/file` | Propietario | Entrega ZIP por streaming 200/206 y admite un rango; HEAD consulta metadatos. |
| `GET` | `/api/v1/download-jobs/{jobId}/file-link` | Propietario | Devuelve la ruta del archivo del mismo origen. |
| `POST` | `/api/v1/download-jobs/{jobId}/activity`, `/api/v1/download-jobs/{jobId}/complete` | Propietario | Registra espera/guardado y confirma automáticamente el archivo cerrado para limpiar. |
| `GET` | `/api/v1/locales/{locale}` | Público | Devuelve el catálogo publicado del idioma solicitado. |
| `GET` | `/api/v1/seo/metadata`, `/api/v1/seo/html`, `/api/v1/seo/image` | Público | Sirve metadatos, HTML inicial y tarjetas PNG de páginas públicas. |
| `GET` | `/api/v1/seo/sitemap.xml`, `/api/v1/seo/sitemap/{group}/{page}.xml` | Público | Sirve el índice y las páginas del mapa del sitio. |

</details>

<details>
<summary><strong>API administrativa</strong></summary>

Todas estas rutas exigen sesión `ADMIN`, salvo el login.

| Método | Ruta | Permiso | Descripción |
| --- | --- | --- | --- |
| `POST` | `/api/v1/admin/auth/login` | Público | Abre una sesión administrativa. |
| `GET` | `/api/v1/admin/auth/me` | `ADMIN` | Consulta la sesión administrativa. |
| `POST` | `/api/v1/admin/auth/logout` | `ADMIN` | Cierra la sesión administrativa. |
| `GET`, `POST` | `/api/v1/admin/bundles` | `ADMIN` | Lista o crea bundles administrados. |
| `GET`, `POST` | `/api/v1/admin/bundles/custom-tags` | `ADMIN` | Lista o añade etiquetas compartidas para bundles. |
| `PATCH`, `DELETE` | `/api/v1/admin/bundles/{bundleId}` | `ADMIN` | Actualiza o elimina un bundle administrado. |
| `GET` | `/api/v1/admin/software-requests` | `ADMIN` | Lista las solicitudes de software y permite filtrarlas por estado. |
| `PATCH` | `/api/v1/admin/software-requests/{requestId}` | `ADMIN` | Registra la decisión sobre una solicitud de software. |
| `GET`, `POST`, `DELETE` | `/api/v1/admin/apps` | `ADMIN` | Lista, crea o elimina todo el catálogo de aplicaciones. |
| `GET` | `/api/v1/admin/apps/export.csv` | `ADMIN` | Exporta el catálogo en CSV con las columnas `tags` y `editor`; las etiquetas se separan con punto y coma. |
| `PATCH`, `DELETE` | `/api/v1/admin/apps/{appId}` | `ADMIN` | Actualiza o elimina una aplicación. |
| `PUT` | `/api/v1/admin/apps/{appId}/tags` | `ADMIN` | Reemplaza sus etiquetas. |
| `PATCH` | `/api/v1/admin/apps/{appId}/sources/{sourceId}` | `ADMIN` | Actualiza una fuente de descarga. |
| `GET`, `PUT` | `/api/v1/admin/apps/{appId}/linux/sources/{sourceRef}/profile` | `ADMIN` | Consulta o guarda el perfil de instalación Linux de una fuente. |
| `GET`, `PUT` | `/api/v1/admin/apps/{appId}/linux/dependencies` | `ADMIN` | Consulta o guarda las dependencias Linux de una aplicación. |
| `POST` | `/api/v1/admin/apps/{appId}/generate-description` | `ADMIN` | Encola la generación de descripción. |
| `GET` | `/api/v1/admin/apps/absence-verifications/summary` | `ADMIN` | Resume ausencias verificadas y pendientes. |
| `GET`, `POST` | `/api/v1/admin/apps/{appId}/absence-verification` | `ADMIN` | Consulta o confirma la ausencia de instaladores. |
| `POST` | `/api/v1/admin/apps/{appId}/manual-installer-inspections` | `ADMIN` | Inicia una inspección manual. |
| `GET` | `/api/v1/admin/apps/{appId}/manual-installer-inspections/current` | `ADMIN` | Recupera la inspección abierta. |
| `GET` | `/api/v1/admin/apps/{appId}/manual-installer-inspections/{inspectionId}` | `ADMIN` | Consulta una inspección. |
| `POST` | `/api/v1/admin/apps/{appId}/manual-installer-inspections/{inspectionId}/apply` | `ADMIN` | Revalida y publica sus resultados. |
| `POST` | `/api/v1/admin/app-discoveries` | `ADMIN` | Analiza una web oficial. |
| `GET` | `/api/v1/admin/app-discoveries/{discoveryId}` | `ADMIN` | Consulta un descubrimiento. |
| `POST` | `/api/v1/admin/app-discoveries/{discoveryId}/apply` | `ADMIN` | Aplica un descubrimiento. |
| `GET`, `POST` | `/api/v1/admin/scraper/runs` | `ADMIN` | Lista o crea ejecuciones del scraper. |
| `GET` | `/api/v1/admin/scraper/current`, `/api/v1/admin/scraper/logs`, `/api/v1/admin/scraper/queues`, `/api/v1/admin/scraper/event` | `ADMIN` | Consulta la ejecución, los registros, las colas o el estado actual de las colas con su versión. |
| `GET` | `/api/v1/admin/scraper/failed-items` | `ADMIN` | Lista los elementos del pipeline que siguen fallidos. |
| `POST` | `/api/v1/admin/scraper/queues/recover-stuck`, `/api/v1/admin/scraper/queues/retry-failed`, `/api/v1/admin/scraper/queues/prune-terminal` | `ADMIN` | Recupera, reintenta o limpia elementos de cola. |
| `POST` | `/api/v1/admin/scraper/commands` | `ADMIN` | Envía un comando durable al scraper. |
| `POST` | `/api/v1/admin/scraper/descriptions/enqueue-missing` | `ADMIN` | Encola descripciones ausentes. |
| `POST` | `/api/v1/admin/scraper/descriptions/regenerate` | `ADMIN` | Solicita la regeneración de descripciones por procedencia. |
| `GET` | `/api/v1/admin/audit` | `ADMIN` | Consulta la auditoría administrativa. |
| `GET` | `/api/v1/admin/semantic/overview` | `ADMIN` | Consulta salud, modelo aprovisionado, cobertura e indexador. |
| `GET`, `POST` | `/api/v1/admin/semantic/models` | `ADMIN` | Lista los modelos y la selección actual o importa un ZIP de hasta 2 GiB sin activarlo. |
| `POST` | `/api/v1/admin/semantic/models/{modelId}/activate` | `ADMIN` | Con `confirmed=true`, solicita la activación del modelo y la reindexación. |
| `WS` | `/api/v1/admin/scraper/ws` | `ADMIN` | Notifica cambios del scraper al origen web autorizado. |

</details>

### Acceso directo a cada servicio

Las operaciones de esta sección **solo están disponibles en el servicio indicado**. Algunas rutas coinciden con otras de la web. Por ejemplo, `/api/health` comprueba Core en el dominio público y el Scraper en `http://scraper-api:8000`. Los puertos locales son los predeterminados de Compose y se pueden cambiar en `.env`.

| Servicio | Desde el equipo local | Desde la red de Compose |
| --- | --- | --- |
| Core | `http://127.0.0.1:8081` | `http://core-api:8080` |
| Download Worker | `http://127.0.0.1:8084` | `http://download-worker:8080` |
| Scraper | Sin puerto publicado | `http://scraper-api:8000` |
| Semántico | `http://127.0.0.1:8001` | `http://semantic-service:8000` |
| Notification | `http://127.0.0.1:8083` | `http://notification-service:8080` |
| Translation | `http://127.0.0.1:8085` | `http://translation-service:8080` |

Con Core en marcha, [`GET /v3/api-docs`](http://127.0.0.1:8081/v3/api-docs) devuelve el OpenAPI en JSON que springdoc genera a partir de sus controladores. [Swagger UI](http://127.0.0.1:8081/swagger-ui/index.html) permite explorar ese JSON. Ambos admiten acceso sin sesión **directamente en Core**. En `batchdownloader.dev` esas dos rutas devuelven `404`.

- **Interno** requiere la cabecera `X-Internal-Service-Token` y no usa CSRF.
- **Operativo** carece de autenticación de aplicación y debe restringirse por red.

<details>
<summary><strong>Endpoints internos y operativos por servicio</strong></summary>

| Servicio | Método y ruta | Permiso | Descripción |
| --- | --- | --- | --- |
| Core | `POST /internal/v1/download-jobs/{jobId}/item-metadata` | Interno | Entrega al worker metadatos seguros de items fallidos. |
| Core | `POST /internal/v1/download-jobs/{jobId}/storage` | Interno | Reserva global FIFO, identificada por el intento del worker. |
| Core | `GET /internal/v1/semantic/bundles/source-status`, `/internal/v1/semantic/bundles/documents` | Interno | Expone la revisión y los documentos de bundles públicos al indexador. |
| Download Worker | `GET /internal/v1/storage/inventory`, `DELETE /internal/v1/jobs/{jobId}/files` | Interno | Reconcilia espacio y confirma limpieza después de detener escritores. |
| Scraper | `GET /api/health`, `/api/health/live`, `/api/health/ready` | Operativo | Salud general, liveness y readiness. |
| Scraper | `GET /internal/v1/metrics` | Interno | Expone métricas Prometheus del pool. |
| Scraper | `GET /internal/v1/semantic/documents` | Interno | Pagina documentos para el índice semántico. |
| Scraper | `GET /internal/v1/semantic/source-status` | Interno | Último run terminado (`completed`, `partial` o `failed`), o `null`; permite indexar después del scraper. |
| Scraper | `GET /internal/v1/sources/{source_ref}/resolution` | Interno | Resuelve una fuente validada para descarga. |
| Scraper | `GET /internal/v1/sources/{source_ref}/size` | Interno | Revalida tamaño con HEAD sin retener conexión SQL durante la red; devuelve sourceRef y expectedSizeBytes, o null si no puede conocerlo. |
| Scraper | `POST /internal/v1/content/descriptions/enqueue-missing`, `/internal/v1/content/descriptions/generate` | Interno | Encola descripciones o genera una concreta. |
| Scraper | `POST /internal/v1/content/descriptions/regenerate` | Interno | Encola la regeneración de descripciones por procedencia. |
| Scraper | `GET /internal/v1/linux/apps/{app_id}/sources/{source_ref}/profile`, `PUT /internal/v1/linux/apps/{app_id}/sources/{source_ref}/profile` | Interno | Consulta o guarda un perfil de instalación Linux. |
| Scraper | `GET /internal/v1/linux/apps/{app_id}/dependencies`, `PUT /internal/v1/linux/apps/{app_id}/dependencies` | Interno | Consulta o guarda las dependencias Linux. |
| Scraper | `POST /internal/v1/admin/apps/{app_id}/manual-installer-inspections` | Interno | Crea una inspección de instaladores. |
| Scraper | `GET /internal/v1/admin/apps/{app_id}/manual-installer-inspections/current`, `/internal/v1/admin/apps/{app_id}/manual-installer-inspections/{inspection_id}` | Interno | Recupera la inspección actual o una concreta. |
| Scraper | `POST /internal/v1/admin/apps/{app_id}/manual-installer-inspections/{inspection_id}/apply` | Interno | Aplica una inspección revalidada. |
| Scraper | `POST /internal/v1/admin/app-discoveries` | Interno | Inicia el descubrimiento de una aplicación. |
| Scraper | `GET /internal/v1/admin/app-discoveries/{discovery_id}` | Interno | Consulta el descubrimiento. |
| Scraper | `POST /internal/v1/admin/app-discoveries/{discovery_id}/apply` | Interno | Aplica un descubrimiento revalidado. |
| Semántico | `GET /semantic/health`, `/semantic/health/live`, `/semantic/health/ready` | Operativo | Salud general, liveness y readiness. |
| Semántico | `GET /internal/v1/metrics` | Interno | Expone métricas Prometheus. |
| Semántico | `POST /internal/v1/semantic/search`, `/internal/v1/semantic/bundles/search` | Interno | Busca aplicaciones o bundles por similitud semántica. |
| Semántico | `GET /internal/v1/semantic/models`, `POST /internal/v1/semantic/models` | Interno | Lista los modelos y la selección actual o importa un ZIP sin activarlo. |
| Semántico | `POST /internal/v1/semantic/models/{model_id}/activate` | Interno | Con `confirmed=true`, registra la activación pendiente para el indexador. |
| Java | `GET /actuator/health`, `/actuator/health/liveness`, `/actuator/health/readiness`, `/actuator/info`, `/actuator/prometheus` | Operativo | Salud, información y métricas de Core, Worker, Notification y Translation. |
| Core | `GET /v3/api-docs`, `/swagger-ui/index.html` | Operativo | OpenAPI generado y Swagger UI de Core. |
| Scraper y Semántico | `GET /openapi.json`, `/docs`, `/redoc` | Operativo | Cada servicio ofrece su propio OpenAPI, Swagger UI y ReDoc. En la web, `/openapi.json` corresponde al contrato de IA. |

</details>

## Variables de entorno

Compose GHCR usa el `.env` raíz. Las tablas indican los archivos generados de desarrollo y los nombres equivalentes de GHCR cuando difieren.

<details>
<summary><strong>Globales</strong> — <code>.env</code></summary>

| Variables | Uso |
| --- | --- |
| `GHCR_REGISTRY`, `GHCR_OWNER`, `GHCR_IMAGE_PREFIX`, `GHCR_IMAGE_TAG` | Nombre y etiqueta de las imágenes publicadas. |
| `MYSQL_ROOT_PASSWORD`, `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_HOST_PORT` | Credenciales, base y puerto host de MySQL. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST_PORT` | Credenciales, base y puerto host de PostgreSQL/pgvector. |
| `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS`, `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_HOST_PORT`, `RABBITMQ_MANAGEMENT_HOST_PORT`, `RABBITMQ_COMMAND_EXCHANGE`, `RABBITMQ_EVENT_EXCHANGE` | Acceso, puertos y exchanges de RabbitMQ. |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_CORE_ACCESS_KEY`, `MINIO_CORE_SECRET_KEY`, `MINIO_WORKER_ACCESS_KEY`, `MINIO_WORKER_SECRET_KEY` | Identidades de administración, lectura y escritura de MinIO. |
| `MINIO_API_HOST_PORT`, `MINIO_CONSOLE_HOST_PORT`, `MINIO_ENDPOINT`, `MINIO_ZIP_BUCKET`, `MINIO_ZIP_QUOTA`, `MINIO_STALE_UPLOADS_EXPIRY`, `MINIO_STALE_UPLOADS_CLEANUP_INTERVAL` | Red, bucket, cuota y limpieza de artefactos. |
| `MINIO_PROMETHEUS_AUTH_TYPE` | Modo de autenticación de las métricas Prometheus de MinIO. |
| `APP_PUBLIC_BASE_URL`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `NOTIFICATION_TOKEN_ENCRYPTION_KEY`, `SCRAPER_INTERNAL_SERVICE_TOKEN`, `SCRAPER_URL_PROTECTION_SECRET` | URL pública, integraciones y secretos compartidos. |
| `CORE_API_ADMIN_USERNAME`, `CORE_API_ADMIN_EMAIL`, `CORE_API_ADMIN_PASSWORD`, `CORE_API_DOWNLOAD_OWNER_SECRET` | Bootstrap de administrador y firma de propietarios anónimos. Si habilitas la administración, usa una contraseña de entre 8 caracteres y 72 bytes UTF-8, con mayúscula, minúscula, número y carácter especial. |
| `WEBAPP_HOST_PORT`, `CORE_API_HOST_PORT`, `SEMANTIC_SERVICE_HOST_PORT`, `NOTIFICATION_SERVICE_HOST_PORT`, `DOWNLOAD_WORKER_HOST_PORT`, `TRANSLATION_SERVICE_HOST_PORT` | Puertos publicados en el host. |

</details>

<details>
<summary><strong>Scraper</strong> — <code>api/scraper/.env</code></summary>

| Variables | Uso |
| --- | --- |
| `SCRAPER_APP_NAME`, `SCRAPER_WINSTALL_BASE_URL`, `SCRAPER_WINSTALL_API_BASE_URL` | Identidad del servicio y orígenes de Winstall. |
| `SCRAPER_REQUEST_TIMEOUT_SECONDS`, `SCRAPER_MAX_REDIRECTS`, `SCRAPER_MAX_DOWNLOAD_SIZE_BYTES`, `SCRAPER_ICON_MAX_BYTES`, `SCRAPER_ALLOWED_DOWNLOAD_SCHEMES`, `SCRAPER_PLAYWRIGHT_TIMEOUT_MS` | Límites de red, descargas, iconos y navegador. |
| `SCRAPER_MANUAL_INSPECTION_TTL_HOURS`, `SCRAPER_MANUAL_INSPECTION_MAX_ATTEMPTS`, `SCRAPER_MANUAL_PAGE_MAX_BYTES` | Caducidad y límites de inspecciones manuales. |
| `SCRAPER_SO_FILTER_CONCURRENCY`, `SCRAPER_SO_FILTER_MAX_ATTEMPTS` | Concurrencia y reintentos del filtro por sistema operativo. |
| `SCRAPER_SCRAPE_CONCURRENCY`, `SCRAPER_CPU_THREAD_WORKERS`, `SCRAPER_SCHEDULER_TIMEZONE`, `SCRAPER_SCHEDULER_HOUR`, `SCRAPER_SCHEDULER_MINUTE`, `SCRAPER_RUN_ON_STARTUP`, `SCRAPER_SCRAPE_MAX_APPS`, `SCRAPER_SCRAPE_APP_TIMEOUT_SECONDS` | Workers, horario y alcance de cada barrido. |
| `SCRAPER_WORKER_HEARTBEAT_INTERVAL_SECONDS`, `SCRAPER_WORKER_HEARTBEAT_STALE_SECONDS`, `SCRAPER_WORKER_FAILURE_THRESHOLD` | Salud de scheduler y workers. |
| `SCRAPER_LLM_OPENAI_API_KEY`, `SCRAPER_LLM_OPENAI_BASE_URL`, `SCRAPER_LLM_OPENAI_MODEL` | Credencial opcional, URL y modelo de OpenAI para generar descripciones. |
| `SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED` | Permite a OpenAI buscar en la web al generar descripciones. Por defecto, `false`. |
| `SCRAPER_LLM_MAX_CONCURRENCY`, `SCRAPER_LLM_MAX_APPS_PER_RUN`, `SCRAPER_LLM_REQUEST_TIMEOUT_SECONDS` | Límites de generación de descripciones. |
| `SCRAPER_DATABASE_HOST`, `SCRAPER_DATABASE_PORT`, `SCRAPER_DATABASE_POOL_TIMEOUT_SECONDS`, `SCRAPER_DATABASE_POOL_RECYCLE_SECONDS` | Conexión MySQL, tiempo de espera y reciclaje de conexiones. |
| `SCRAPER_DATABASE_POOL_MAX`, `SCRAPER_DATABASE_MAX_OVERFLOW` | Tamaño y conexiones extra de `scraper-api` en Compose local (4+2). |
| `SCRAPER_SCHEDULER_DATABASE_POOL_MAX`, `SCRAPER_SCHEDULER_DATABASE_MAX_OVERFLOW` | Tamaño y conexiones extra de `scraper-scheduler` en Compose local (8+4). |
| `SCRAPER_API_SCRAPER_DATABASE_POOL_MAX`, `SCRAPER_API_SCRAPER_DATABASE_MAX_OVERFLOW` | Límites equivalentes de `scraper-api` en Compose GHCR. |
| `SCRAPER_SCHEDULER_SCRAPER_DATABASE_POOL_MAX`, `SCRAPER_SCHEDULER_SCRAPER_DATABASE_MAX_OVERFLOW` | Límites equivalentes de `scraper-scheduler` en Compose GHCR. |

</details>

<details>
<summary><strong>Core API</strong> — <code>services/core-api/.env</code></summary>

| Variables | Uso |
| --- | --- |
| `CORE_API_SERVER_PORT`, `CORE_API_SCRAPER_API_URL`, `CORE_API_SEMANTIC_SERVICE_URL`, `CORE_API_DOWNLOAD_WORKER_URL`, `CORE_API_SEMANTIC_REQUEST_TIMEOUT` | Puerto, URLs internas y tiempo de espera del servicio semántico. |
| `CORE_API_BCRYPT_STRENGTH`, `CORE_API_DB_POOL_MIN`, `CORE_API_DB_POOL_MAX`, `CORE_API_DB_POOL_TIMEOUT`, `CORE_API_AUTH_HASH_CONCURRENCY`, `CORE_API_AUTH_HASH_QUEUE`, `CORE_API_AUTH_HASH_WAIT` | Coste de hash, pool MySQL (2–5) y admisión de autenticación. |
| `CORE_API_AUTH_LOGIN_MAX_PER_MINUTE`, `CORE_API_AUTH_MAGIC_LINK_MAX_PER_EMAIL_HOUR`, `CORE_API_AUTH_MAGIC_LINK_MAX_PER_IP_HOUR`, `CORE_API_SESSION_TIMEOUT`, `CORE_API_MAGIC_LINK_TTL`, `CORE_API_MAGIC_LINK_PENDING_CLEANUP_INTERVAL` | Rate limits de autenticación, caducidad de enlaces/sesiones y limpieza de solicitudes pendientes. |
| `CORE_API_OUTBOX_DELAY`, `CORE_API_OUTBOX_CLAIM_LEASE`, `CORE_API_OUTBOX_CONFIRM_TIMEOUT`, `CORE_API_RETENTION_INTERVAL`, `CORE_API_MESSAGE_RETENTION`, `CORE_API_AUDIT_RETENTION`, `CORE_API_REQUIRE_HTTPS`, `CORE_API_COOKIE_SECURE` | Outbox, retención y seguridad HTTP/cookies. |
| `DOWNLOAD_MAX_APPS`, `DOWNLOAD_ANONYMOUS_MAX_CREATES_PER_HOUR`, `DOWNLOAD_ANONYMOUS_MAX_CREATES_PER_IP_HOUR`, `DOWNLOAD_SSE_HEARTBEAT` | Tamaño de selección, frecuencia de creación y SSE; la concurrencia depende de bytes, sin cuotas por cantidad de trabajos. |
| `DOWNLOAD_ZIP_RETENTION` | Tiempo de retención de los ZIP de descarga. |
| `CORE_API_CATALOG_CACHE_MAXIMUM_SIZE`, `CORE_API_CATALOG_CACHE_TTL`, `CORE_API_DOWNLOAD_EVENTS_QUEUE` | Caché de catálogo y cola de eventos. |

</details>

<details>
<summary><strong>Download Worker</strong> — <code>services/download-worker/.env</code></summary>

| Variables | Uso |
| --- | --- |
| `DOWNLOAD_WORKER_SERVER_PORT`; `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD` | Puerto e inbox idempotente compartido en MySQL; migraciones propias del worker. |
| `DOWNLOAD_WORKER_DB_POOL_TIMEOUT` | Espera máxima en milisegundos para obtener una conexión del pool MySQL (10000 por defecto). |
| `DOWNLOAD_WORKER_COMMAND_EXCHANGE`, `DOWNLOAD_WORKER_EVENT_EXCHANGE`, `DOWNLOAD_WORKER_INPUT_ROUTING_KEY`, `DOWNLOAD_WORKER_INPUT_QUEUE`, `DOWNLOAD_WORKER_CANCELLATION_ROUTING_KEY`, `DOWNLOAD_WORKER_CANCELLATION_QUEUE`, `DOWNLOAD_WORKER_DLX`, `DOWNLOAD_WORKER_DLQ`, `DOWNLOAD_WORKER_CAPACITY_WAIT_QUEUE`, `DOWNLOAD_WORKER_SOURCE_RESOLVER_URL`, `DOWNLOAD_WORKER_CORE_API_URL` | Topología RabbitMQ y servicios internos. |
| `DOWNLOAD_WORKER_CAPACITY_WAIT_DELAY`, `DOWNLOAD_WORKER_CANCELLATION_CONCURRENCY`, `DOWNLOAD_WORKER_RETRY_ATTEMPTS`, `DOWNLOAD_WORKER_RETRY_INITIAL_INTERVAL`, `DOWNLOAD_WORKER_RETRY_MULTIPLIER`, `DOWNLOAD_WORKER_RETRY_MAX_INTERVAL` | Espera de capacidad, cancelaciones y reintentos. |
| `DOWNLOAD_WORKER_ARTIFACT_RETENTION`, `DOWNLOAD_WORKER_SOURCE_RESOLVER_TIMEOUT`, `DOWNLOAD_WORKER_CORE_API_TIMEOUT` | Retención y timeouts internos. |
| `DOWNLOAD_WORKER_MAX_ITEMS`, `DOWNLOAD_WORKER_MAX_FILE_SIZE`, `DOWNLOAD_WORKER_MAX_REDIRECTS`, `DOWNLOAD_WORKER_CONNECT_TIMEOUT`, `DOWNLOAD_WORKER_REQUEST_TIMEOUT` | Límites de cada descarga. |
| `DOWNLOAD_WORKER_LINUX_INSTALLER_ENABLED` | Habilita la generación del instalador Linux en el worker. |
| `DOWNLOAD_WORKER_PER_JOB_CONCURRENCY`, `DOWNLOAD_WORKER_PACKAGING_CONCURRENCY`, `DOWNLOAD_WORKER_ZIP_LEVEL` | Conexiones por trabajo y control de CPU: Oracle usa dos empaquetados globales por servidor y nivel ZIP cero. Véase [escalado local](docs/deployment/escalado-local.md). |
| `DOWNLOAD_WORKER_MIN_FREE_SPACE`, `DOWNLOAD_WORKER_MULTIPART_PART_SIZE`, `DOWNLOAD_WORKER_TEMP_DIRECTORY` | Margen libre del host, subida multipart y temporal; no hay exclusividad por tamaño. |
| `DOWNLOAD_WORKER_INBOX_LEASE`, `DOWNLOAD_WORKER_RETENTION_INTERVAL`, `DOWNLOAD_WORKER_MESSAGE_RETENTION`, `DOWNLOAD_WORKER_HEARTBEAT_INTERVAL`, `DOWNLOAD_WORKER_HEARTBEAT_STALE_AFTER` | Lease, limpieza y salud del worker. |

</details>

<details>
<summary><strong>Notification Service</strong> — <code>services/notification-service/.env</code></summary>

| Variables | Uso |
| --- | --- |
| `NOTIFICATION_SERVICE_SERVER_PORT`, `NOTIFICATION_RETRY_MAX_ATTEMPTS`, `NOTIFICATION_RETRY_INITIAL_INTERVAL`, `NOTIFICATION_RETRY_MULTIPLIER`, `NOTIFICATION_RETRY_MAX_INTERVAL` | Puerto y política de reintentos. |
| `NOTIFICATION_SERVICE_INBOX_URL`, `NOTIFICATION_SERVICE_INBOX_USERNAME`, `NOTIFICATION_SERVICE_INBOX_LEASE_DURATION`, `NOTIFICATION_SERVICE_RETENTION_INTERVAL`, `NOTIFICATION_SERVICE_MESSAGE_RETENTION`, `NOTIFICATION_SERVICE_HEARTBEAT_INTERVAL`, `NOTIFICATION_SERVICE_HEARTBEAT_STALE_AFTER` | Inbox H2, lease, limpieza y salud. |
| `NOTIFICATION_SERVICE_TRANSLATION_URL`, `NOTIFICATION_SERVICE_TRANSLATION_CONNECT_TIMEOUT`, `NOTIFICATION_SERVICE_TRANSLATION_REQUEST_TIMEOUT`, `NOTIFICATION_SERVICE_TRANSLATION_CACHE_TTL`, `NOTIFICATION_SERVICE_TRANSLATION_FALLBACK_LOCALE` | Endpoint interno, timeouts, caché y fallback del servicio de traducciones. |
| `NOTIFICATION_SERVICE_RESEND_BASE_URL`, `NOTIFICATION_SERVICE_RESEND_CONNECT_TIMEOUT`, `NOTIFICATION_SERVICE_RESEND_REQUEST_TIMEOUT` | Endpoint y timeouts de Resend. |

</details>

<details>
<summary><strong>Semantic Service</strong> — <code>services/semantic-service/.env</code></summary>

La búsqueda semántica utiliza los vectores vigentes aunque la cobertura sea parcial, sin mezclar coincidencias literales. El indexador sondea el final del scraper cada 300 segundos por defecto y lo procesa también fuera de la ventana nocturna (01:00–07:00, Europe/Madrid); conserva además los barridos de esa ventana para otros cambios. El checkpoint solo avanza cuando termina de indexar o el catálogo está vacío, por lo que los reinicios y fallos se reintentan.

| Variables | Uso |
| --- | --- |
| `SEMANTIC_MODEL_DIR`, `SEMANTIC_MODEL_RUNTIME_CACHE_DIR`, `SEMANTIC_MODEL_MANIFEST_NAME`, `SEMANTIC_DEVICE` | Ranura local, caché de inferencia y contrato del modelo aprovisionado. |
| `SEMANTIC_MODELS_VOLUME_NAME` | Nombre del volumen Docker que contiene los modelos. |
| `SEMANTIC_CANDIDATE_LIMIT`, `SEMANTIC_INDEX_BATCH_SIZE`, `SEMANTIC_INDEX_INTERVAL_SECONDS`, `SEMANTIC_INDEX_LEASE_SECONDS`, `SEMANTIC_SEARCH_TIMEOUT_SECONDS` | Búsqueda e indexación. |
| `SEMANTIC_DATABASE_HOST`, `SEMANTIC_DATABASE_PORT` | Host y puerto de PostgreSQL. |
| `SEMANTIC_API_DB_POOL_MIN`, `SEMANTIC_API_DB_POOL_MAX`, `SEMANTIC_INDEXER_DB_POOL_MIN`, `SEMANTIC_INDEXER_DB_POOL_MAX`, `SEMANTIC_DB_POOL_TIMEOUT_SECONDS`, `SEMANTIC_DB_POOL_MAX_LIFETIME_SECONDS` | Pools PostgreSQL por proceso. |
| `SEMANTIC_SEARCH_CONCURRENCY`, `SEMANTIC_SEARCH_CAPACITY_WAIT_SECONDS`, `SEMANTIC_BACKGROUND_TIMEZONE`, `SEMANTIC_BACKGROUND_START_HOUR`, `SEMANTIC_BACKGROUND_END_HOUR` | Admisión y ventana de fondo. |
| `SEMANTIC_WORKER_HEARTBEAT_INTERVAL_SECONDS`, `SEMANTIC_WORKER_HEARTBEAT_STALE_SECONDS`, `SEMANTIC_WORKER_FAILURE_THRESHOLD` | Salud del indexador. |
| `SEMANTIC_DATABASE_ROLE`, `SEMANTIC_INDEXER_DATABASE_ROLE` | Roles `api` e `indexer` en Compose local. |
| `SEMANTIC_SERVICE_SEMANTIC_DATABASE_ROLE`, `SEMANTIC_INDEXER_SEMANTIC_DATABASE_ROLE` | Roles equivalentes en Compose GHCR. |
| `SEMANTIC_CORE_API_URL`, `SEMANTIC_SCRAPER_API_URL` | URLs de Core y Scraper, que proporcionan los documentos de bundles y aplicaciones para el índice. |

</details>

<details>
<summary><strong>Translation y Frontend</strong></summary>

| Servicio | Variables | Uso |
| --- | --- | --- |
| Translation | `TRANSLATION_SERVICE_SERVER_PORT`, `TRANSLATION_SERVICE_LOCALES_PATH`, `TRANSLATION_SERVICE_CACHE_MAX_AGE` | Puerto, directorio de JSON precompilados por idioma y caché HTTP. |
| Frontend | `VITE_API_BASE_URL` | Base opcional de la API; vacía usa el mismo origen. |

</details>

## Estados de los jobs

Las cuentas pueden proponer aplicaciones y consultar su revisión en
`/dashboard/software-requests`; la administración las revisa en
`/admin/software-requests`. La propuesta no abre su URL ni incorpora software
automáticamente. [Alcance, validación y evidencias](docs/tfg/alcance-enero-2027.md).

### Trabajo de descarga

El presupuesto global de 10 GiB incluye temporales, ZIP, multipart y reservas.
Los trabajos esperan en FIFO estricto si su pico estimado no cabe; crear uno
devuelve 202 también en ese caso. `estimatedBytes`, `reservedBytes` y
`queuePosition` muestran esta admisión. [Funcionamiento y limpieza](services/download-worker/README.md).

| Estado | Preparación terminada | Descargable | Descripción |
| --- | :---: | :---: | --- |
| `QUEUED` | No | No | Aceptado y esperando worker o capacidad. |
| `RESOLVING` | No | No | Resolviendo fuentes verificadas. |
| `DOWNLOADING` | No | No | Descargando y validando instaladores. |
| `PACKAGING` | No | No | Generando y subiendo el ZIP. |
| `READY` | Sí | Sí | Todos los instaladores están disponibles. |
| `PARTIAL` | Sí | Sí | El ZIP existe, pero algún item falló o requiere descarga manual. |
| `MANUAL_ONLY` | Sí | Sí | El ZIP contiene solamente accesos a descargas manuales. |
| `FAILED` | Sí | No | El trabajo terminó sin un artefacto utilizable. |
| `CANCELLED` | Sí | No | El propietario canceló el trabajo. |
| `EXPIRED` | Sí | No | El artefacto se ha retirado durante la limpieza. |

`READY` significa ZIP preparado. `deliveryStatus` distingue `WAITING`,
`TRANSFERRING`, `SAVED` y `CLEANING`; `deliveryBytes` informa del avance de entrega.
Solo el cierre correcto del archivo gestionado confirma el guardado. SSE sigue
durante la entrega y emite `removed` después de limpiar; las lecturas posteriores
devuelven 404. Sin conexión se limpia tras un minuto, o tras cinco minutos de
transferencia sin avance; esperar conectado en FIFO mantiene el trabajo.

### Item de descarga

| Estado | Descripción |
| --- | --- |
| `QUEUED` | Espera procesamiento. |
| `RESOLVING` | Busca la fuente del instalador. |
| `DOWNLOADING` | Transfiere y valida el archivo. |
| `COMPLETED` | Archivo listo para empaquetar. |
| `FAILED` | No pudo completarse. |
| `CANCELLED` | Se canceló con el trabajo. |

## Seguridad y accesibilidad

- [Política de seguridad](SECURITY.md): alcance, contacto privado y datos necesarios para comunicar una posible vulnerabilidad.
- [Accesibilidad](ACCESSIBILITY.md): objetivo WCAG 2.2 AA, estado de la evaluación, limitaciones y cómo comunicar barreras.

## Licencia

Este proyecto está bajo la Licencia GNU GENERAL PUBLIC LICENSE 3.0. Para más detalles, consulte el archivo [LICENSE](LICENSE).

## Personas

### Autor

<table>
    <tr>
        <td align="center">
            <a href="https://joseleelportfolio.vercel.app/">
                <img src="https://github.com/Joseleelsuper.png" width="100px;" alt="José Gallardo"/>
                <br />
                <sub><b>José Gallardo Caballero</b></sub>
            </a>
        </td>
    </tr>
</table>

### Tutores

<table>
    <tr>
        <td align="center">
            <a href="https://github.com/JoseManuelAroca">
                <img src="https://github.com/JoseManuelAroca.png" width="100px;" alt="José Manuel Aroca Fernández"/>
                <br />
                <sub><b>José Manuel Aroca Fernández</b></sub>
            </a>
        </td>
        <td align="center">
            <a href="https://github.com/RodrigoPascual">
                <img src="https://github.com/RodrigoPascual.png" width="100px;" alt="Rodrigo Pascual García"/>
                <br />
                <sub><b>Rodrigo Pascual García</b></sub>
            </a>
        </td>
    </tr>
</table>

---

Volver al [índice](#Índice).
