-- Mantiene los índices de V15 para búsquedas que combinan varios estados.
ALTER TABLE software_apps
    ADD INDEX ix_apps_available_downloads (
        app_status, catalog_status, download_count DESC, normalized_name, id
    ),
    ADD INDEX ix_apps_available_updated (
        app_status, catalog_status, catalog_review_priority, updated_at DESC, normalized_name, id
    ),
    ALGORITHM=INPLACE, LOCK=NONE;
