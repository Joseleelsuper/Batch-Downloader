package es.ubu.batchdownloader.admin;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import es.ubu.batchdownloader.admin.AdminCatalogDtos.UpsertAppRequest;
import es.ubu.batchdownloader.catalog.CatalogRepository;
import java.time.Clock;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

/** Reproduce la columna obligatoria sin valor por defecto de la migración 20260713_0009. */
@Testcontainers(disabledWithoutDocker = true)
class AdminAppCreationMySqlTest {
    @Container
    private static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.4.13.1");

    @Test
    void createsAppWithoutClaimingSupportForThePendingWindowsSource() {
        var jdbc = new JdbcTemplate(new DriverManagerDataSource(
                MYSQL.getJdbcUrl(), MYSQL.getUsername(), MYSQL.getPassword()));
        jdbc.execute("""
                CREATE TABLE software_apps (
                    id BINARY(16) PRIMARY KEY, winstall_id VARCHAR(180), slug VARCHAR(180),
                    name VARCHAR(180), normalized_name VARCHAR(180), description TEXT,
                    long_description TEXT, long_description_en TEXT, long_description_status VARCHAR(32),
                    publisher VARCHAR(180), icon_url TEXT, official_url TEXT, latest_version VARCHAR(100),
                    app_status VARCHAR(32), metadata_json JSON, operating_systems_json JSON NOT NULL,
                    version BIGINT, created_at DATETIME, updated_at DATETIME)
                """);
        jdbc.execute("""
                CREATE TABLE software_app_tags (id BINARY(16), software_app_id BINARY(16),
                    tag VARCHAR(100), normalized_tag VARCHAR(100), source VARCHAR(32), created_at DATETIME)
                """);
        jdbc.execute("""
                CREATE TABLE download_sources (id BINARY(16), software_app_id BINARY(16),
                    operating_system VARCHAR(32), architecture VARCHAR(32), initial_url TEXT,
                    resolver_type VARCHAR(50), resolver_config JSON, resolution_status VARCHAR(32),
                    validation_status VARCHAR(32), version BIGINT, created_at DATETIME, updated_at DATETIME)
                """);
        var catalog = mock(CatalogRepository.class);
        var clock = Clock.systemUTC();
        var repository = new AdminAppRepository(jdbc, catalog, new AdminAppExportRepository(jdbc),
                mock(InstallerAbsenceRepository.class), new AdminAppSourceRepository(jdbc, catalog, clock), clock);

        repository.create(new UpsertAppRequest(null, null, "Editor", null, null, null, null,
                null, "https://example.org", null, null, List.of("Audio")));

        assertThat(jdbc.queryForObject("""
                SELECT a.operating_systems_json FROM software_apps a
                JOIN download_sources d ON d.software_app_id = a.id
                JOIN software_app_tags t ON t.software_app_id = a.id
                WHERE a.slug = 'editor' AND t.normalized_tag = 'audio' AND d.operating_system = 'windows'
                  AND d.resolution_status = 'requires_manual_review' AND d.validation_status = 'unchecked'
                """, String.class)).isEqualTo("[]");
    }
}
