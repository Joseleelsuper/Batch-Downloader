package es.ubu.batchdownloader.seo;

import es.ubu.batchdownloader.catalog.CatalogDtos.DownloadOption;
import es.ubu.batchdownloader.catalog.CatalogProjectionRepository;
import es.ubu.batchdownloader.common.UuidBytes;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** Lee únicamente metadatos públicos; cada consulta vuelve a comprobar su visibilidad. */
@Repository
public class SeoRepository {
    static final int SITEMAP_PAGE_SIZE = 1_000;
    private final JdbcTemplate jdbc;
    private final CatalogProjectionRepository projections;

    public SeoRepository(JdbcTemplate jdbc, CatalogProjectionRepository projections) {
        this.projections = projections;
        this.jdbc = jdbc;
    }

    public record Page(UUID id, String name, String description, String publisher) {}
    public record SitemapEntry(UUID id, LocalDateTime updatedAt) {}

    record Application(UUID id, String name, String description, String englishDescription,
            String publisher, boolean available) {}
    record Entry(UUID id, String name) {}

    Optional<Application> app(String identifier) {
        byte[] id = uuid(identifier);
        return jdbc.query("""
                SELECT id, name, description, long_description, long_description_en, publisher, catalog_status
                FROM software_apps
                WHERE app_status = 'active'
                  AND ((? IS NOT NULL AND id = ?) OR slug = ? OR winstall_id = ?)
                LIMIT 1
                """, (rs, row) -> {
                    String localized = rs.getString("long_description");
                    return new Application(UuidBytes.toUuid(rs.getBytes("id")), rs.getString("name"),
                            localized == null || localized.isBlank() ? rs.getString("description") : localized,
                            rs.getString("long_description_en"), rs.getString("publisher"),
                            "available".equals(rs.getString("catalog_status")));
                }, id, id, identifier, identifier).stream().findFirst();
    }

    List<DownloadOption> options(Application app) {
        return app.available() ? projections.downloadOptions(app.id()) : List.of();
    }

    private List<Entry> entries(String sql, Object... args) {
        return jdbc.query(sql, (rs, row) -> new Entry(UuidBytes.toUuid(rs.getBytes("id")), rs.getString("name")), args);
    }

    List<Entry> listing(int page) {
        return entries("""
                SELECT id, name FROM software_apps
                WHERE app_status = 'active' AND catalog_status = 'available'
                ORDER BY download_count DESC, normalized_name, id LIMIT 13 OFFSET ?
                """, (page - 1) * 12L);
    }

    List<Entry> collection(String key, boolean platform) {
        String match = platform ? """
                EXISTS (SELECT 1 FROM download_sources ds WHERE ds.software_app_id = a.id
                    AND ds.catalog_available = 1 AND ds.operating_system = ?)
                """ : """
                EXISTS (SELECT 1 FROM software_app_tags t WHERE t.software_app_id = a.id
                    AND t.normalized_tag = ?)
                """;
        return entries("""
                SELECT a.id, a.name FROM software_apps a
                WHERE a.app_status = 'active' AND a.catalog_status = 'available' AND
                """ + match + " ORDER BY a.download_count DESC, a.normalized_name, a.id LIMIT 12", key);
    }

    public Optional<Page> bundle(String identifier) {
        byte[] id = uuid(identifier);
        return jdbc.query("""
                SELECT id, name, description FROM bundles
                WHERE visibility IN ('public', 'official')
                  AND ((? IS NOT NULL AND id = ?) OR slug = ?)
                LIMIT 1
                """, (rs, row) -> new Page(UuidBytes.toUuid(rs.getBytes("id")),
                        rs.getString("name"), rs.getString("description"), null),
                id, id, identifier).stream().findFirst();
    }

    /** Autoriza solo el shell genérico, sin leer nombre, descripción ni contenido privado. */
    public boolean privateBundleAccessible(String identifier, UUID viewerId, boolean administrator) {
        byte[] id = uuid(identifier);
        return !jdbc.query("""
                SELECT id FROM bundles
                WHERE visibility = 'private'
                  AND ((? IS NOT NULL AND id = ?) OR slug = ?)
                  AND (? = TRUE OR owner_id = ?)
                LIMIT 1
                """, (rs, row) -> rs.getBytes("id"),
                id, id, identifier, administrator, viewerId.toString()).isEmpty();
    }

    public long sitemapCount(String group) {
        Long count = jdbc.queryForObject("SELECT COUNT(*) FROM " + sitemapSource(group), Long.class);
        return count == null ? 0 : count;
    }

    public long catalogAvailableCount() {
        Long count = jdbc.queryForObject("""
                SELECT COUNT(*) FROM software_apps
                WHERE app_status = 'active' AND catalog_status = 'available'
                """, Long.class);
        return count == null ? 0 : count;
    }

    public long publicBundleCount() {
        Long count = jdbc.queryForObject("SELECT COUNT(*) FROM bundles WHERE visibility IN ('public','official')", Long.class);
        return count == null ? 0 : count;
    }

    /** Una página acotada evita cargar el catálogo entero al servir un sitemap. */
    public List<SitemapEntry> sitemapEntries(String group, int page) {
        return jdbc.query("SELECT id, updated_at FROM " + sitemapSource(group)
                        + " ORDER BY id LIMIT ? OFFSET ?",
                (rs, row) -> new SitemapEntry(UuidBytes.toUuid(rs.getBytes("id")),
                        rs.getTimestamp("updated_at").toLocalDateTime()),
                SITEMAP_PAGE_SIZE, (long) (page - 1) * SITEMAP_PAGE_SIZE);
    }

    private static String sitemapSource(String group) {
        return switch (group) {
            case "apps" -> "software_apps WHERE app_status = 'active'";
            case "bundles" -> "bundles WHERE visibility IN ('public', 'official')";
            default -> throw new IllegalArgumentException("invalid_sitemap_group");
        };
    }

    private static byte[] uuid(String value) {
        try {
            return UuidBytes.fromUuid(UUID.fromString(value));
        } catch (IllegalArgumentException exception) {
            return null;
        }
    }
}
