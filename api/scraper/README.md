# Batch Downloader Scraper

Servicio interno Python para sincronizar el catalogo de Winstall, resolver instaladores
desde webs oficiales y exponer endpoints MVP de busqueda/descarga.

## Comandos

```bash
pip install -r requirements-dev.txt
python -m playwright install --only-shell chromium
alembic upgrade head
uvicorn app.main:app
python -m app.worker scrape-once
python -m app.worker scheduler
pytest
```

El scheduler debe ejecutarse como proceso separado de FastAPI para evitar trabajos
duplicados cuando existan varias replicas.

## Inspecciones manuales de instaladores

Core es la única fachada para el navegador. Los endpoints equivalentes del
scraper viven bajo
`/internal/v1/admin/apps/{appId}/manual-installer-inspections` y requieren
`X-Internal-Service-Token`. Las URLs del instalador y de su página se cifran en
`manual_installer_inspections`; `result_json`, respuestas y
`manual_installer_enrichment.payload_json` nunca incluyen la URL final.

El scheduler mantiene un único consumidor de esa cola con lease, reintentos y
backoff. Una inspección caduca por defecto a las 24 horas. Página, icono e IA
pueden producir avisos; un binario sin HTTPS público, firma coherente o
confianza `validated` siempre bloquea la publicación. `apply` vuelve a validar
el artefacto y comprueba `expectedAppVersion` antes de escribir metadatos,
fuente y candidato dentro de una sola transacción.

Configuración: `SCRAPER_MANUAL_INSPECTION_TTL_HOURS`,
`SCRAPER_MANUAL_INSPECTION_MAX_ATTEMPTS` y
`SCRAPER_MANUAL_PAGE_MAX_BYTES`.

## Generacion de descripciones

Cada petición a la IA devuelve una descripción larga en español y otra en inglés.
El trabajo solo se completa cuando ambas son válidas. Las aplicaciones antiguas sin
versión inglesa se pueden reencolar desde la administración del catálogo.

El scraper genera las descripciones exclusivamente con OpenAI mediante Responses API.
El modelo predeterminado es `gpt-6-luna`. En Compose, declara `SCRAPER_LLM_OPENAI_API_KEY`,
`SCRAPER_LLM_OPENAI_BASE_URL` y `SCRAPER_LLM_OPENAI_MODEL` en el `.env` raíz.
Si la clave está vacía, la generación queda desactivada.
No se crean claves ni se realizan regeneraciones durante la configuración.

La búsqueda web está desactivada por defecto. Con
`SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED=true`, OpenAI puede usar `web_search` para
confirmar la identidad de la aplicación o contrastar datos. El prompt pide limitar
las consultas al nombre y al editor públicos.
Las descripciones se redactan a partir del contexto del catálogo o de las
inspecciones y de conocimientos fiables, y conservan el formato bilingüe sin URL.
El prompt evita conjeturas y permite textos breves sin relleno.
Si la aplicación no puede identificarse, OpenAI devuelve
`{"error":"insufficient_evidence"}` y se conserva el texto anterior.

Durante una pausa por cuota, errores transitorios o problemas de configuración
del modelo, el worker aplaza la tarea y deja de tomar nuevas fichas.
Los tiempos de espera respetan
`Retry-After`, `X-RateLimit-Reset-*` y las variables existentes
`SCRAPER_LLM_RATE_LIMIT_COOLDOWN_SECONDS`, `SCRAPER_LLM_TRANSIENT_COOLDOWN_SECONDS`
y `SCRAPER_LLM_MODEL_ERROR_COOLDOWN_SECONDS`.

Administración → Scraper conserva «Encolar sin descripción» y permite regenerar
textos de IA, manuales o todos. «Manuales» se refiere a la autoría del texto,
no al origen de la aplicación; también incluye textos históricos sin marca de IA.
Las marcas manuales explícitas prevalecen sobre modelos antiguos. «Todas» incluye
aplicaciones activas sin texto. Las acciones procesan lotes de 100 por cursor UUID,
saltan tareas activas y generan ambas versiones mediante IA.

El contrato `POST /api/v1/admin/scraper/descriptions/regenerate?scope=ai|manual|all`
acepta `after=<UUID>` y devuelve HTTP 202 con `matched`, `enqueued`, `alreadyActive`
y `nextAfter`. Requiere sesión ADMIN y CSRF; cada lote se audita.

Los textos anteriores y su procedencia se conservan ante fallos. Las nuevas
regeneraciones comprueban la huella de ambos textos antes de generar y de guardar,
para no sobrescribir ediciones posteriores al encolado. Las ediciones de cualquiera
de los idiomas se registran como `admin_manual`; guardar textos intactos conserva
su origen. Los intentos fallidos se detallan en logs, sin sustituir la procedencia
correspondiente al texto guardado. No se reconstruyen ediciones históricas sin rastro.
