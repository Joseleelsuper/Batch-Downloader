package es.ubu.batchdownloader.migration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.time.LocalDateTime;
import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.FlywayException;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

/** Verifica las migraciones Flyway contra el mismo MySQL 8.4 utilizado en producción. */
@Testcontainers(disabledWithoutDocker = true)
class CoreMySqlMigrationTest {
    @Container
    private static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.4.13.1")
            .withDatabaseName("batch_downloader")
            .withUsername("batch")
            .withPassword("batch-test")
            .withCommand("--log-bin-trust-function-creators=1");

    /** Prepara un snapshot V11, prueba los preflights y completa las migraciones vigentes. */
    @BeforeAll
    static void migrateCoreSchema() throws SQLException {
        try (Connection connection = connection(); Statement statement = connection.createStatement()) {
            statement.execute("""
                    CREATE TABLE catalog_counters (
                        id INT NOT NULL PRIMARY KEY,
                        version BIGINT NOT NULL DEFAULT 0,
                        updated_at DATETIME(6) NOT NULL
                    )
                    """);
            statement.execute("INSERT INTO catalog_counters VALUES (1, 0, UTC_TIMESTAMP(6))");
            statement.execute("""
                    CREATE TABLE software_apps (
                        id BINARY(16) NOT NULL,
                        app_status VARCHAR(32) NOT NULL,
                        catalog_status VARCHAR(16) NULL,
                        catalog_review_priority TINYINT(1)
                            GENERATED ALWAYS AS (
                                CASE WHEN catalog_status = 'review' THEN 1 ELSE 0 END
                            ) STORED,
                        catalog_review_source_count INT UNSIGNED NOT NULL DEFAULT 0,
                        normalized_name VARCHAR(180) NOT NULL,
                        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                        PRIMARY KEY (id)
                    )
                    """);
        }
        Flyway flyway = Flyway.configure()
                .dataSource(MYSQL.getJdbcUrl(), MYSQL.getUsername(), MYSQL.getPassword())
                .baselineOnMigrate(true)
                .baselineVersion("1")
                .locations("classpath:db/migration")
                .load();
        Flyway.configure()
                .dataSource(MYSQL.getJdbcUrl(), MYSQL.getUsername(), MYSQL.getPassword())
                .baselineOnMigrate(true)
                .baselineVersion("1")
                .locations("classpath:db/migration")
                .target("11")
                .load()
                .migrate();

        try (Connection connection = connection()) {
            execute(connection, """
                    INSERT INTO bundles (
                        id, slug, name, description, type, visibility, owner_username, owner_id,
                        created_at, updated_at
                    ) VALUES (UUID_TO_BIN(?), 'unresolved-owner', 'Unresolved owner', NULL,
                        'user', 'private', 'missing-user', NULL, NOW(), NOW())
                    """, UUID.randomUUID().toString());
        }
        org.assertj.core.api.Assertions.assertThatThrownBy(flyway::migrate)
                .isInstanceOf(FlywayException.class)
                .hasMessageContaining("V12");

        try (Connection connection = connection()) {
            assertThat(flywayVersion(connection)).isEqualTo("11");
            execute(connection, "DELETE FROM bundles WHERE slug = 'unresolved-owner'");
            execute(connection, """
                    INSERT INTO SPRING_SESSION (
                        PRIMARY_ID, SESSION_ID, CREATION_TIME, LAST_ACCESS_TIME,
                        MAX_INACTIVE_INTERVAL, EXPIRY_TIME, PRINCIPAL_NAME
                    ) VALUES (?, ?, 0, 0, 1800, 1800000, 'legacy-principal')
                    """, UUID.randomUUID().toString(), UUID.randomUUID().toString());
            execute(connection, """
                    INSERT INTO software_requests (
                        id, requested_name, official_url, description, generated_description,
                        status, requester_email, created_at, updated_at
                    ) VALUES (UUID_TO_BIN(?), 'obsolete-request', 'https://example.test/app',
                        'obsolete', NULL, 'pending', NULL, NOW(), NOW())
                    """, UUID.randomUUID().toString());
        }
        flyway.repair();
        org.assertj.core.api.Assertions.assertThatThrownBy(flyway::migrate)
                .isInstanceOf(FlywayException.class)
                .hasMessageContaining("V17");

        try (Connection connection = connection()) {
            assertThat(flywayVersion(connection)).isEqualTo("16.2");
            assertThat(count(connection, "software_requests")).isEqualTo(1L);
            execute(connection, "DELETE FROM software_requests");
        }
        flyway.repair();

        assertProjectionTableBlocksV17(flyway, true);
        assertProjectionTableBlocksV17(flyway, false);
        migrateIdentityFromV28(flyway);
    }

    private static void migrateIdentityFromV28(Flyway flyway) throws SQLException {
        Flyway v28 = Flyway.configure().configuration(flyway.getConfiguration()).target("28").load();
        v28.migrate();
        try (Connection connection = connection()) {
            execute(connection, """
                    INSERT INTO pending_magic_link_requests
                        (id, email, normalized_email, token_hash, locale, expires_at, created_at)
                    VALUES (?, 'pending@example.test', 'pending@example.test', ?, 'es',
                        DATE_ADD(NOW(6), INTERVAL 15 MINUTE), NOW(6))
                    """, UUID.randomUUID().toString(), "f".repeat(64));
            execute(connection, """
                    INSERT INTO core_users
                        (id, username, normalized_username, email, normalized_email, password_hash,
                         email_verified, role, enabled, created_at, updated_at)
                    VALUES ('legacy-admin', 'legacy-admin', 'legacy-admin', 'legacy@example.test',
                        'legacy@example.test', 'legacy-hash', TRUE, 'ADMIN', TRUE, NOW(6), NOW(6))
                    """);
            execute(connection, """
                    INSERT INTO SPRING_SESSION
                        (PRIMARY_ID, SESSION_ID, CREATION_TIME, LAST_ACCESS_TIME, MAX_INACTIVE_INTERVAL,
                         EXPIRY_TIME, PRINCIPAL_NAME)
                    VALUES (?, ?, 0, 0, 1800, 1800000, 'legacy-admin')
                    """, UUID.randomUUID().toString(), UUID.randomUUID().toString());
            for (String aggregate : new String[] {"user", "pending_magic_link"}) {
                execute(connection, """
                        INSERT INTO core_outbox_events
                            (id, aggregate_type, aggregate_id, event_type, routing_key, payload, occurred_at, next_attempt_at)
                        VALUES (?, ?, ?, 'notification.email.requested', 'email', JSON_OBJECT(), NOW(6), NOW(6))
                        """, UUID.randomUUID().toString(), aggregate, UUID.randomUUID().toString());
            }
        }
        flyway.migrate();
        v28.validate();
        try (Connection connection = connection(); Statement statement = connection.createStatement()) {
            assertThat(flywayVersion(connection)).isEqualTo("30");
            try (ResultSet indexes = statement.executeQuery("""
                    SELECT GROUP_CONCAT(column_name ORDER BY seq_in_index)
                    FROM information_schema.statistics
                    WHERE table_schema = DATABASE() AND table_name = 'software_apps'
                      AND index_name IN ('ix_apps_available_downloads', 'ix_apps_available_updated')
                    GROUP BY index_name ORDER BY index_name
                    """)) {
                assertThat(indexes.next()).isTrue();
                assertThat(indexes.getString(1)).isEqualTo(
                        "app_status,catalog_status,download_count,normalized_name,id");
                assertThat(indexes.next()).isTrue();
                assertThat(indexes.getString(1)).isEqualTo(
                        "app_status,catalog_status,catalog_review_priority,updated_at,normalized_name,id");
            }
            try (ResultSet rows = statement.executeQuery("""
                    SELECT
                        (SELECT COUNT(*) FROM pending_magic_link_requests),
                        (SELECT COUNT(*) FROM core_outbox_events WHERE aggregate_type = 'pending_magic_link'),
                        (SELECT COUNT(*) FROM core_outbox_events WHERE aggregate_type = 'user')
                    """)) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getInt(1)).isZero();
                assertThat(rows.getInt(2)).isZero();
                assertThat(rows.getInt(3)).isEqualTo(1);
            }
            assertThat(count(connection, "SPRING_SESSION")).isZero();
            execute(connection, "UPDATE core_users SET password_hash = 'rotated-hash' WHERE id = 'legacy-admin'");
            try (ResultSet rows = statement.executeQuery("""
                    SELECT credentials_version, COLLATION(normalized_email)
                    FROM core_users WHERE id = 'legacy-admin'
                    """)) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getLong(1)).isEqualTo(2);
                assertThat(rows.getString(2)).isEqualTo("utf8mb4_0900_bin");
            }
            execute(connection, "DELETE FROM core_users WHERE id = 'legacy-admin'");
            execute(connection, "DELETE FROM core_outbox_events WHERE aggregate_type = 'user'");
        }
    }

    /**
     * Comprueba catálogo, administración, cascadas de bundles y atomicidad de triggers.
     *
     * @throws SQLException si MySQL rechaza una operación del contrato migrado
     */
    @Test
    void migratesCatalogAdminBundlesTriggersDeletionAndRollback() throws SQLException {
        UUID appId = UUID.randomUUID();
        String userId = UUID.randomUUID().toString();
        UUID bundleId = UUID.randomUUID();

        try (Connection connection = connection()) {
            insertCatalogApp(connection, appId);
            assertCatalogReviewSortUsesGeneratedPriority(connection);
            insertUser(connection, userId);
            insertBundleGraph(connection, bundleId, appId, userId);
            assertThat(count(connection, "SPRING_SESSION")).isZero();
            assertThat(columnCount(connection, "bundles", "owner_username")).isZero();
            assertThat(columnNullable(connection, "download_job_items", "source_ref")).isTrue();
            assertThat(columnNullable(connection, "download_jobs", "artifact_size_bytes")).isTrue();
            assertThat(columnNullable(connection, "download_jobs", "artifact_sha256")).isTrue();
            assertThat(columnNullable(connection, "download_jobs", "wait_reason")).isTrue();
            assertThat(columnNullable(connection, "download_jobs", "retry_at")).isTrue();
            assertThat(tableExists(connection, "download_job_linux_context")).isTrue();
            assertThat(tableExists(connection, "catalog_source_projections")).isFalse();
            assertThat(tableExists(connection, "catalog_app_projections")).isFalse();
            assertThat(tableExists(connection, "software_requests")).isFalse();
            assertThat(tableExists(connection, "pending_magic_link_requests")).isTrue();
            assertThat(columnNullable(connection, "download_job_linux_context", "linux_target"))
                    .isFalse();
            assertThat(columnNullable(connection, "download_job_linux_context", "architecture"))
                    .isFalse();
            assertThat(columnNullable(connection, "download_job_linux_context", "dependencies"))
                    .isFalse();
            assertThat(tableExists(connection, "oauth_identities")).isFalse();
            assertThat(columnNullable(connection, "core_users", "password_hash")).isTrue();
            assertThat(columnCount(connection, "core_users", "notify_on_job_completion")).isZero();
            assertThat(columnCount(connection, "download_jobs", "notify_when_ready")).isZero();
            execute(connection, """
                    INSERT INTO admin_audit_logs (
                        id, actor, action, target_type, target_id, safe_metadata, created_at
                    ) VALUES (UUID_TO_BIN(?), 'migration-admin', 'VERIFY', 'schema', NULL,
                        JSON_OBJECT('safe', TRUE), NOW())
                    """, UUID.randomUUID().toString());
            assertThat(count(connection, "admin_audit_logs")).isEqualTo(1L);

            execute(connection, "DELETE FROM bundles WHERE id = UUID_TO_BIN(?)", bundleId.toString());
            assertThat(count(connection, "bundle_items")).isZero();
            assertThat(count(connection, "bundle_tags")).isZero();
            assertThat(count(connection, "bundle_stars")).isZero();

            UUID firstJob = UUID.randomUUID();
            insertDownloadJob(connection, firstJob, userId);
            insertDownloadItem(connection, firstJob, appId, "PENDING");
            long catalogVersion = catalogVersion(connection);
            execute(connection, "UPDATE download_job_items SET status = 'COMPLETED' WHERE job_id = ?",
                    firstJob.toString());
            assertThat(downloadCount(connection, appId)).isEqualTo(1L);
            assertThat(catalogVersion(connection)).isEqualTo(catalogVersion + 1);
            execute(connection, "UPDATE download_job_items SET status = 'COMPLETED' WHERE job_id = ?",
                    firstJob.toString());
            assertThat(downloadCount(connection, appId)).isEqualTo(1L);
            assertThat(catalogVersion(connection)).isEqualTo(catalogVersion + 1);

            UUID secondJob = UUID.randomUUID();
            insertDownloadJob(connection, secondJob, userId);
            insertDownloadItem(connection, secondJob, appId, "COMPLETED");
            assertThat(downloadCount(connection, appId)).isEqualTo(2L);

            connection.setAutoCommit(false);
            UUID rolledBackJob = UUID.randomUUID();
            insertDownloadJob(connection, rolledBackJob, userId);
            insertDownloadItem(connection, rolledBackJob, appId, "COMPLETED");
            assertThat(downloadCount(connection, appId)).isEqualTo(3L);
            connection.rollback();
            connection.setAutoCommit(true);
            assertThat(downloadCount(connection, appId)).isEqualTo(2L);

            assertThat(tableExists(connection, "download_job_storage")).isTrue();
            assertThat(tableExists(connection, "download_job_receipts")).isTrue();
            Flyway latest = Flyway.configure()
                    .dataSource(MYSQL.getJdbcUrl(), MYSQL.getUsername(), MYSQL.getPassword())
                    .locations("classpath:db/migration")
                    .load();
            assertThat(latest.info().pending()).isEmpty();
            assertThat(latest.migrate().migrationsExecuted).isZero();
        }
    }

    private static Connection connection() throws SQLException {
        return DriverManager.getConnection(MYSQL.getJdbcUrl(), MYSQL.getUsername(), MYSQL.getPassword());
    }

    private static void insertCatalogApp(Connection connection, UUID appId) throws SQLException {
        execute(connection, """
                INSERT INTO software_apps (
                    id, app_status, catalog_status, catalog_review_source_count, normalized_name
                ) VALUES (UUID_TO_BIN(?), 'active', 'available', 0, 'migration-test')
                """, appId.toString());
    }

    private static void assertCatalogReviewSortUsesGeneratedPriority(Connection connection)
            throws SQLException {
        insertCatalogAppForSort(
                connection,
                UUID.randomUUID(),
                "available",
                "priority-recent",
                LocalDateTime.of(2040, 1, 1, 0, 0));
        insertCatalogAppForSort(
                connection,
                UUID.randomUUID(),
                "available",
                "priority-older",
                LocalDateTime.of(2020, 1, 1, 0, 0));
        insertCatalogAppForSort(
                connection,
                UUID.randomUUID(),
                "review",
                "priority-review",
                LocalDateTime.of(2050, 1, 1, 0, 0));

        try (Statement statement = connection.createStatement();
                ResultSet result = statement.executeQuery("""
                        SELECT normalized_name
                        FROM software_apps
                        WHERE app_status = 'active'
                        ORDER BY catalog_review_priority ASC, updated_at DESC,
                                 normalized_name ASC, id ASC
                        """)) {
            java.util.ArrayList<String> orderedNames = new java.util.ArrayList<>();
            while (result.next()) {
                orderedNames.add(result.getString(1));
            }
            assertThat(orderedNames).containsExactly(
                    "priority-recent", "migration-test", "priority-older", "priority-review");
        }
    }

    private static void insertCatalogAppForSort(
            Connection connection,
            UUID appId,
            String status,
            String normalizedName,
            LocalDateTime updatedAt) throws SQLException {
        execute(connection, """
                INSERT INTO software_apps (
                    id, app_status, catalog_status, catalog_review_source_count,
                    normalized_name, updated_at
                ) VALUES (UUID_TO_BIN(?), 'active', ?, 0, ?, ?)
                """, appId.toString(), status, normalizedName, updatedAt);
    }

    private static void assertProjectionTableBlocksV17(Flyway flyway, boolean sourceTable)
            throws SQLException {
        UUID appId = UUID.randomUUID();
        UUID sourceRef = UUID.randomUUID();
        try (Connection connection = connection()) {
            insertCatalogProjection(connection, appId);
            if (sourceTable) {
                execute(connection, """
                        INSERT INTO catalog_source_projections (
                            source_ref, app_id, trust_status, artifact_format, platform,
                            architecture, size_bytes, sha256, updated_at
                        ) VALUES (?, ?, 'trusted', 'zip', 'windows', 'x86_64', NULL, NULL, NOW(6))
                        """, sourceRef.toString(), appId.toString());
            }
        }

        assertThatThrownBy(flyway::migrate)
                .isInstanceOf(FlywayException.class)
                .hasMessageContaining("V17");

        try (Connection connection = connection()) {
            assertThat(flywayVersion(connection)).isEqualTo("16.2");
            assertThat(count(connection, "catalog_app_projections")).isEqualTo(1L);
            assertThat(count(connection, "catalog_source_projections"))
                    .isEqualTo(sourceTable ? 1L : 0L);
            if (sourceTable) {
                execute(connection, "DELETE FROM catalog_source_projections WHERE source_ref = ?",
                        sourceRef.toString());
            }
            execute(connection, "DELETE FROM catalog_app_projections WHERE app_id = ?",
                    appId.toString());
        }
        flyway.repair();
    }

    private static void insertCatalogProjection(Connection connection, UUID appId)
            throws SQLException {
        execute(connection, """
                INSERT INTO catalog_app_projections (
                    app_id, slug, name, publisher, description, downloadable, updated_at
                ) VALUES (?, ?, 'Migration projection', NULL, NULL, FALSE, NOW(6))
                """, appId.toString(), "migration-projection-" + appId);
    }

    private static void insertUser(Connection connection, String userId) throws SQLException {
        execute(connection, """
                INSERT INTO core_users (
                    id, username, normalized_username, email, normalized_email, password_hash,
                    email_verified, role, enabled, created_at, updated_at
                ) VALUES (?, 'migration-user', 'migration-user', 'migration@example.test',
                    'migration@example.test', NULL, TRUE, 'USER', TRUE, NOW(6), NOW(6))
                """, userId);
    }

    private static void insertBundleGraph(
            Connection connection, UUID bundleId, UUID appId, String userId) throws SQLException {
        execute(connection, """
                INSERT INTO bundles (
                    id, slug, name, description, type, visibility, owner_id,
                    created_at, updated_at
                ) VALUES (UUID_TO_BIN(?), 'migration-bundle', 'Migration bundle', NULL,
                    'USER', 'PRIVATE', ?, NOW(), NOW())
                """, bundleId.toString(), userId);
        execute(connection, """
                INSERT INTO bundle_items (id, bundle_id, software_app_id, sort_order, created_at)
                VALUES (UUID_TO_BIN(?), UUID_TO_BIN(?), UUID_TO_BIN(?), 0, NOW())
                """, UUID.randomUUID().toString(), bundleId.toString(), appId.toString());
        execute(connection, """
                INSERT INTO bundle_tags (id, bundle_id, tag, normalized_tag, created_at)
                VALUES (UUID_TO_BIN(?), UUID_TO_BIN(?), 'Test', 'test', NOW())
                """, UUID.randomUUID().toString(), bundleId.toString());
        execute(connection, """
                INSERT INTO bundle_stars (id, bundle_id, user_key, created_at)
                VALUES (UUID_TO_BIN(?), UUID_TO_BIN(?), 'migration-user', NOW())
                """, UUID.randomUUID().toString(), bundleId.toString());
    }

    private static void insertDownloadJob(Connection connection, UUID jobId, String userId)
            throws SQLException {
        execute(connection, """
                INSERT INTO download_jobs (
                    id, owner_id, status, progress, cancellation_requested,
                    requested_count, accepted_count, omitted_count, created_at, updated_at, expires_at
                ) VALUES (?, ?, 'QUEUED', 0, FALSE, 1, 1, 0, NOW(6), NOW(6), ?)
                """, jobId.toString(), userId, LocalDateTime.now().plusHours(1));
    }

    private static void insertDownloadItem(
            Connection connection, UUID jobId, UUID appId, String status) throws SQLException {
        execute(connection, """
                INSERT INTO download_job_items (
                    id, job_id, app_id, source_ref, app_name, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'Migration app', ?, NOW(6), NOW(6))
                """, UUID.randomUUID().toString(), jobId.toString(), appId.toString(),
                UUID.randomUUID().toString(), status);
    }

    private static long catalogVersion(Connection connection) throws SQLException {
        try (Statement statement = connection.createStatement();
                ResultSet result = statement.executeQuery("SELECT version FROM catalog_counters WHERE id = 1")) {
            result.next();
            return result.getLong(1);
        }
    }

    private static long downloadCount(Connection connection, UUID appId) throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement(
                "SELECT download_count FROM software_apps WHERE id = UUID_TO_BIN(?)")) {
            statement.setString(1, appId.toString());
            try (ResultSet result = statement.executeQuery()) {
                assertThat(result.next()).isTrue();
                return result.getLong(1);
            }
        }
    }

    private static long count(Connection connection, String table) throws SQLException {
        String query = switch (table) {
            case "admin_audit_logs" -> "SELECT COUNT(*) FROM admin_audit_logs";
            case "bundle_items" -> "SELECT COUNT(*) FROM bundle_items";
            case "bundle_tags" -> "SELECT COUNT(*) FROM bundle_tags";
            case "bundle_stars" -> "SELECT COUNT(*) FROM bundle_stars";
            case "SPRING_SESSION" -> "SELECT COUNT(*) FROM SPRING_SESSION";
            case "software_requests" -> "SELECT COUNT(*) FROM software_requests";
            case "catalog_app_projections" -> "SELECT COUNT(*) FROM catalog_app_projections";
            case "catalog_source_projections" -> "SELECT COUNT(*) FROM catalog_source_projections";
            default -> throw new IllegalArgumentException("Tabla no permitida: " + table);
        };
        try (Statement statement = connection.createStatement();
                ResultSet result = statement.executeQuery(query)) {
            assertThat(result.next()).isTrue();
            return result.getLong(1);
        }
    }

    private static long columnCount(Connection connection, String table, String column)
            throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement("""
                SELECT COUNT(*)
                FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?
                """)) {
            statement.setString(1, table);
            statement.setString(2, column);
            try (ResultSet result = statement.executeQuery()) {
                assertThat(result.next()).isTrue();
                return result.getLong(1);
            }
        }
    }

    private static boolean columnNullable(Connection connection, String table, String column)
            throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement("""
                SELECT IS_NULLABLE
                FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?
                """)) {
            statement.setString(1, table);
            statement.setString(2, column);
            try (ResultSet result = statement.executeQuery()) {
                assertThat(result.next()).isTrue();
                return "YES".equals(result.getString(1));
            }
        }
    }

    private static boolean tableExists(Connection connection, String table) throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement("""
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = DATABASE() AND table_name = ?
                """)) {
            statement.setString(1, table);
            try (ResultSet result = statement.executeQuery()) {
                assertThat(result.next()).isTrue();
                return result.getLong(1) == 1L;
            }
        }
    }

    private static String flywayVersion(Connection connection) throws SQLException {
        try (Statement statement = connection.createStatement();
                ResultSet result = statement.executeQuery(
                        "SELECT version FROM flyway_schema_history WHERE success = TRUE "
                                + "ORDER BY installed_rank DESC LIMIT 1")) {
            assertThat(result.next()).isTrue();
            return result.getString(1);
        }
    }

    private static void execute(Connection connection, String sql, Object... parameters)
            throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement(sql)) {
            for (int index = 0; index < parameters.length; index++) {
                statement.setObject(index + 1, parameters[index]);
            }
            statement.executeUpdate();
        }
    }
}
