package es.ubu.batchdownloader.seo;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import es.ubu.batchdownloader.bundle.BundleValues;
import java.net.URI;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Resuelve la misma información para HTML inicial, navegación React y tarjetas sociales. */
@Service
public class SeoService {
    static final String BRAND = "Batch Downloader";
    private static final String CATALOG_PATH = "/catalog";
    private static final String BUNDLE_CATALOG_PATH = "/catalog/bundles";
    static final String APP_PREFIX = "/catalog/app/";
    static final String BUNDLE_PREFIX = "/bundles/";
    private static final String INDEX = "index, follow";
    private static final String NOINDEX = "noindex, follow";
    private static final String WEB_PAGE = "WebPage";
    private static final Map<String, String> CATALOG_DEFAULT_FILTERS = Map.of(
            "status", "available", "sort", "downloads", "page", "1", "pageSize", "12");
    static final Map<String, List<String>> PUBLIC_PAGES = SeoStaticAssets.pages();
    private static final Map<String, String> PRIVATE_PAGES = Map.ofEntries(
            Map.entry("/login", "Accede a tu cuenta"), Map.entry("/admin/login", "Acceso de administración"),
            Map.entry("/dashboard", "Mi panel"), Map.entry("/profile", "Mi perfil"),
            Map.entry("/dashboard/bundles", "Mis bundles"), Map.entry("/dashboard/bundles/new", "Crear bundle"),
            Map.entry("/admin", "Administración"), Map.entry("/admin/apps", "Administrar aplicaciones"),
            Map.entry("/admin/bundles", "Administrar bundles"), Map.entry("/admin/scraper", "Administrar scraper"),
            Map.entry("/admin/semantic", "Administrar búsqueda semántica"), Map.entry("/admin/audit", "Auditoría"),
            Map.entry("/error", "No se pudo completar la solicitud"));
    private final SeoRepository repository;
    private final ObjectMapper mapper;
    private final String baseUrl;

    public SeoService(SeoRepository repository, ObjectMapper mapper,
            @Value("${app.public-base-url}") String publicBaseUrl) {
        this.repository = repository;
        this.mapper = mapper;
        URI configured = URI.create(publicBaseUrl);
        if (!("http".equals(configured.getScheme()) || "https".equals(configured.getScheme()))
                || configured.getHost() == null || configured.getRawUserInfo() != null
                || configured.getRawQuery() != null || configured.getRawFragment() != null
                || !(configured.getPath().isEmpty() || "/".equals(configured.getPath()))) {
            throw new IllegalArgumentException("invalid_public_base_url");
        }
        baseUrl = publicBaseUrl.endsWith("/") ? publicBaseUrl.substring(0, publicBaseUrl.length() - 1) : publicBaseUrl;
    }

    public record Metadata(String title, String description, String canonicalUrl, String imageUrl,
            String imageAlt, String robots, String type, Map<String, Object> structuredData,
            @JsonIgnore CatalogContent content, Map<String, String> alternates, @JsonIgnore String listing) {}
    public record Resolution(int status, Metadata metadata) {}

    public Resolution resolve(String requestedPath) {
        String path = path(requestedPath);
        if (CATALOG_PATH.equals(path) && requestedPath != null
                && java.util.regex.Pattern.compile("[?&]bundleType=").matcher(requestedPath).find()) {
            return publicPage(BUNDLE_CATALOG_PATH + requestedPath.substring(CATALOG_PATH.length()),
                    BUNDLE_CATALOG_PATH, PUBLIC_PAGES.get(BUNDLE_CATALOG_PATH));
        }
        List<String> staticPage = PUBLIC_PAGES.get(path);
        if (staticPage != null) return publicPage(requestedPath, path, staticPage);
        String privateTitle = PRIVATE_PAGES.get(path);
        if (privateTitle == null && (path.matches("/dashboard/bundles/[^/]+/edit")
                || path.matches("/admin/semantic/[^/]+"))) privateTitle = "Área personal";
        if (privateTitle != null) return privateShell(path, privateTitle);
        if (path.startsWith(APP_PREFIX) && oneSegment(path, APP_PREFIX)) {
            return repository.app(path.substring(APP_PREFIX.length()))
                    .map(app -> application(app, requestedPath)).orElseGet(this::notFound);
        }
        if (path.startsWith(BUNDLE_PREFIX)) {
            return bundleIdentifier(requestedPath).flatMap(repository::bundle)
                    .map(bundle -> page(BUNDLE_PREFIX + bundle.id(), bundle.name(),
                            fallback(bundle.description(), "Explora las aplicaciones del bundle " + bundle.name() + " y descarga sus instaladores juntos."),
                            INDEX, "CollectionPage", null))
                    .orElseGet(this::notFound);
        }
        return notFound();
    }

    private Resolution publicPage(String requestedPath, String path, List<String> staticPage) {
        if (CATALOG_PATH.equals(path)) {
            var filter = catalogFilter(requestedPath);
            if (filter.isPresent()) {
                var group = filter.get();
                var entries = repository.collection(group.key(), group.platform());
                return page(group.path(), group.title(), group.title() + " con instaladores disponibles. "
                        + "Compara versiones y descarga varias aplicaciones en un ZIP.",
                        entries.isEmpty() ? NOINDEX : INDEX, "CollectionPage", null, null, Map.of(), Map.of(),
                        CatalogContent.listingHtml(entries));
            }
        }
        boolean bundleCatalog = path.startsWith(BUNDLE_CATALOG_PATH);
        boolean filtered = bundleCatalog ? filteredBundleCatalog(requestedPath) : filteredCatalog(requestedPath, path);
        boolean listing = CATALOG_PATH.equals(path) || BUNDLE_CATALOG_PATH.equals(path);
        int catalogPage = listing && !filtered ? catalogPage(requestedPath) : 1;
        if (catalogPage > 1 && (long) (catalogPage - 1) * 12 >= (bundleCatalog
                ? repository.publicBundleCount() : repository.catalogAvailableCount())) filtered = true;
        boolean paginated = listing && catalogPage > 1 && !filtered;
        return page(paginated ? path + "?page=" + catalogPage : path,
                staticPage.getFirst() + (paginated ? " — página " + catalogPage : ""),
                staticPage.get(1) + (paginated ? " Página " + catalogPage + "." : ""),
                filtered ? NOINDEX : INDEX,
                "/".equals(path) ? "WebSite" : WEB_PAGE, null);
    }

    public Resolution privateShell(String path, String title) {
        return page(path, title, "Accede a Batch Downloader para gestionar tu cuenta, tus bundles y tus descargas.",
                NOINDEX, WEB_PAGE, null);
    }

    public Resolution notFound() {
        return error(404, "Página no encontrada", "Esta página no está disponible. Explora el catálogo público de Batch Downloader.");
    }

    public Resolution unavailable() {
        return error(503, "Servicio temporalmente no disponible", "No se pudo consultar el catálogo. Vuelve a intentarlo en unos momentos.");
    }

    private Resolution error(int status, String title, String description) {
        Metadata safe = page("/", title, description, "noindex, nofollow", WEB_PAGE, null).metadata();
        return new Resolution(status, safe);
    }

    private Resolution page(String path, String title, String description, String robots,
            String schemaType, String publisher) {
        return page(path, title, description, robots, schemaType, publisher, null, Map.of(), Map.of(), "");
    }

    private static Optional<CatalogContent.Filter> catalogFilter(String requested) {
        String clean = requested.replaceFirst("&searchMode=(semantic|lexical)$", "");
        return CatalogContent.FILTERS.stream().filter(filter -> filter.path().equals(clean)).findFirst();
    }

    private Resolution application(SeoRepository.Application app, String requested) {
        boolean translated = app.englishDescription() != null && !app.englishDescription().isBlank()
                && !app.englishDescription().equals(app.description());
        boolean english = translated && java.util.regex.Pattern.compile("[?&]lang=en(?:&|$)").matcher(requested).find();
        String path = APP_PREFIX + app.id();
        Map<String, String> alternates = translated
                ? Map.of("es", baseUrl + path, "en", baseUrl + path + "?lang=en") : Map.of();
        Map<String, Object> facts = new LinkedHashMap<>();
        facts.put("name", text(app.name(), 180));
        var body = CatalogContent.app(app, english, repository, facts);
        return page(english ? path + "?lang=en" : path, body.heading(), body.intro(), INDEX,
                "SoftwareApplication", app.publisher(), body, facts, alternates, "");
    }

    private Resolution page(String path, String title, String description, String robots, String schemaType,
            String publisher, CatalogContent body, Map<String, Object> facts, Map<String, String> alternates,
            String listing) {
        String name = text(title, 180);
        String summary = text(description, 260);
        String canonical = baseUrl + path;
        Map<String, Object> structured = new LinkedHashMap<>();
        structured.put("@context", "https://schema.org");
        structured.put("@type", schemaType);
        structured.put("name", name);
        structured.put("description", summary);
        structured.put("url", canonical);
        structured.put("inLanguage", body == null ? "es" : body.language());
        structured.putAll(facts);
        if (publisher != null && !publisher.isBlank()) {
            structured.put("publisher", Map.of("@type", "Organization", "name", text(publisher, 180)));
        }
        return new Resolution(200, new Metadata(name + " | " + BRAND, summary, canonical,
                baseUrl + "/social/card.png?path=" + URLEncoder.encode(path, StandardCharsets.UTF_8) + "&v=3",
                name + " — " + BRAND, robots, "website", Map.copyOf(structured), body, alternates, listing));
    }

    /** No acepta URLs externas, rutas ambiguas ni consultas que puedan filtrarse al documento. */
    static String path(String value) {
        if (value == null || value.isBlank()) return "/";
        if (value.length() > 4_096 || value.indexOf('\\') >= 0 || value.chars().anyMatch(c -> c < 32)) return "";
        try {
            URI uri = URI.create(value);
            if (uri.isAbsolute() || uri.getRawAuthority() != null || uri.getRawFragment() != null) return "";
            String path = uri.getPath();
            if (path == null || !path.startsWith("/") || path.contains("//")
                    || path.chars().anyMatch(c -> c < 32 || c == '\\')) return "";
            return path.length() > 1 && path.endsWith("/") ? path.substring(0, path.length() - 1) : path;
        } catch (IllegalArgumentException exception) {
            return "";
        }
    }

    static Optional<UUID> bundleIdentifier(String requestedPath) {
        String path = path(requestedPath);
        return path.startsWith(BUNDLE_PREFIX) && oneSegment(path, BUNDLE_PREFIX)
                ? BundleValues.parseId(path.substring(BUNDLE_PREFIX.length())) : Optional.empty();
    }

    private static boolean oneSegment(String path, String prefix) {
        return path.length() > prefix.length() && path.indexOf('/', prefix.length()) < 0;
    }

    /** El modo de búsqueda y los filtros por defecto añadidos por React no ocultan el catálogo. */
    private static boolean filteredCatalog(String requested, String path) {
        if (requested == null || !List.of(CATALOG_PATH, "/catalog/tags", "/catalog/editors").contains(path)) return false;
        String query = URI.create(requested).getRawQuery();
        if (query == null || query.isBlank()) return false;
        Set<String> systems = new java.util.HashSet<>();
        for (String pair : query.split("&")) {
            String[] parts = pair.split("=", 2);
            String key = URLDecoder.decode(parts[0], StandardCharsets.UTF_8);
            String value = parts.length > 1 ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8).strip() : "";
            if (value.isEmpty() || isCatalogPageParameter(path, key, value)) continue;
            if (isCatalogFilter(key, value)) return true;
            if ("os".equals(key)) systems.add(value);
        }
        return !systems.isEmpty() && !systems.equals(Set.of("windows", "linux", "macos"));
    }

    private static boolean filteredBundleCatalog(String requested) {
        String query = requested == null ? null : URI.create(requested).getRawQuery();
        if (query == null) return false;
        for (String pair : query.split("&")) {
            String[] parts = pair.split("=", 2);
            String key = URLDecoder.decode(parts[0], StandardCharsets.UTF_8);
            String value = URLDecoder.decode(parts.length > 1 ? parts[1] : "", StandardCharsets.UTF_8);
            if (value.isBlank() || ("page".equals(key) && value.matches("[1-9]\\d{0,8}"))) continue;
            if (Map.of("sort", "downloads", "searchMode", "semantic", "pageSize", "12", "bundleType", "all")
                    .getOrDefault(key, "").equals(value)) continue;
            return true;
        }
        return false;
    }

    private static boolean isCatalogPageParameter(String path, String key, String value) {
        return CATALOG_PATH.equals(path) && "page".equals(key) && value.matches("[1-9]\\d{0,8}");
    }

    private static int catalogPage(String requested) {
        String query = URI.create(requested).getRawQuery();
        if (query == null) return 1;
        for (String pair : query.split("&")) {
            String[] parts = pair.split("=", 2);
            if ("page".equals(URLDecoder.decode(parts[0], StandardCharsets.UTF_8))) {
                String value = URLDecoder.decode(parts.length > 1 ? parts[1] : "", StandardCharsets.UTF_8).strip();
                return value.isEmpty() ? 1 : Integer.parseInt(value);
            }
        }
        return 1;
    }

    private static boolean isCatalogFilter(String key, String value) {
        String defaultValue = CATALOG_DEFAULT_FILTERS.get(key);
        return Set.of("query", "tag", "publisher", "architecture").contains(key)
                || (defaultValue != null && !defaultValue.equals(value));
    }

    private static String fallback(String value, String alternative) {
        return value == null || value.isBlank() ? alternative : value;
    }

    static String text(String value, int length) {
        String cleaned = value.replaceAll("\\s+", " ").strip();
        int count = cleaned.codePointCount(0, cleaned.length());
        return count > length ? cleaned.substring(0, cleaned.offsetByCodePoints(0, length - 1)) + "…" : cleaned;
    }

    static String escape(String value) {
        return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace("\"", "&quot;").replace("'", "&#39;");
    }

    /** Las secuencias HTML y SSI del catálogo nunca se interpretan como marcado o instrucciones. */
    private String safeJson(Object data) {
        try {
            return mapper.writeValueAsString(data)
                    .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
                    .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029");
        } catch (JsonProcessingException exception) {
            throw new IllegalStateException("seo_serialization_failed", exception);
        }
    }

    public String html(Metadata metadata) {
        var body = metadata.content();
        boolean english = body != null && "en".equals(body.language());
        var links = new StringBuilder();
        metadata.alternates().forEach((locale, url) -> links.append("<link rel=\"alternate\" hreflang=\"")
                .append(locale).append("\" href=\"").append(escape(url)).append("\">"));
        if (body != null) {
            links.append("<link rel=\"preload\" as=\"fetch\" crossorigin=\"use-credentials\" href=\"/api/v1/apps/")
                    .append(URI.create(metadata.canonicalUrl()).getPath().substring(APP_PREFIX.length())).append("\">");
        }
        return SeoStaticAssets.HTML.formatted(english ? "en" : "es", links, escape(metadata.title()), escape(metadata.description()), escape(metadata.robots()),
                escape(metadata.canonicalUrl()), escape(metadata.type()), english ? "en_US" : "es_ES", escape(metadata.title()),
                escape(metadata.description()), escape(metadata.canonicalUrl()), escape(metadata.imageUrl()),
                escape(metadata.imageAlt()), escape(metadata.title()), escape(metadata.description()),
                escape(metadata.imageUrl()), escape(metadata.imageAlt()), safeJson(metadata.structuredData()),
                escape(body == null ? metadata.title() : body.heading()), escape(body == null ? metadata.description() : body.intro()),
                body == null ? listingHtml(metadata) : body.html(), english ? "Home" : "Inicio", english ? "Catalog" : "Catálogo",
                english ? "Tags" : "Etiquetas", english ? "Publishers" : "Editores",
                english ? "Terms" : "Condiciones", english ? "Privacy" : "Privacidad");
    }

    private String listingHtml(Metadata metadata) {
        if (!metadata.listing().isEmpty()) return metadata.listing();
        URI uri = URI.create(metadata.canonicalUrl());
        if (!CATALOG_PATH.equals(uri.getPath()) || !INDEX.equals(metadata.robots())) return "";
        int page = catalogPage(uri.toString());
        var apps = repository.listing(page);
        String html = CatalogContent.listingHtml(apps.subList(0, Math.min(12, apps.size())));
        if (page > 1) html += "<a href=\"/catalog" + (page == 2 ? "" : "?page=" + (page - 1)) + "\">Anterior</a> ";
        if (apps.size() > 12) {
            html += "<a href=\"/catalog?page=" + (page + 1) + "\">Siguiente</a>";
        }
        return html;
    }

    public String sitemapIndex() {
        StringBuilder xml = new StringBuilder("<?xml version=\"1.0\" encoding=\"UTF-8\"?><sitemapindex xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">");
        xml.append("<sitemap><loc>").append(escape(baseUrl)).append("/sitemap/static/1.xml</loc></sitemap>");
        for (String group : List.of("apps", "bundles")) {
            long pages = (repository.sitemapCount(group) + SeoRepository.SITEMAP_PAGE_SIZE - 1) / SeoRepository.SITEMAP_PAGE_SIZE;
            if (pages > 24_999) throw new IllegalStateException("sitemap_capacity_exceeded");
            for (int page = 1; page <= pages; page++) {
                xml.append("<sitemap><loc>").append(escape(baseUrl)).append("/sitemap/")
                        .append(group).append('/').append(page).append(".xml</loc></sitemap>");
            }
        }
        return xml.append("</sitemapindex>").toString();
    }

    public Optional<String> sitemap(String group, int page) {
        if (page < 1 || !List.of("static", "apps", "bundles").contains(group)) return Optional.empty();
        StringBuilder xml = new StringBuilder("<?xml version=\"1.0\" encoding=\"UTF-8\"?><urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">");
        if ("static".equals(group)) {
            if (page != 1) return Optional.empty();
            PUBLIC_PAGES.keySet().stream().sorted().forEach(path -> xml.append("<url><loc>")
                    .append(escape(baseUrl + path)).append("</loc></url>"));
            for (var collection : CatalogContent.FILTERS) {
                if (repository.collection(collection.key(), collection.platform()).isEmpty()) continue;
                xml.append("<url><loc>").append(escape(baseUrl + collection.path())).append("</loc></url>");
            }
            long catalogPages = (repository.catalogAvailableCount() + 11) / 12;
            for (long catalogPage = 2; catalogPage <= Math.min(catalogPages, 50_000L - PUBLIC_PAGES.size() - CatalogContent.FILTERS.size()); catalogPage++) {
                xml.append("<url><loc>").append(escape(baseUrl + CATALOG_PATH))
                        .append("?page=").append(catalogPage).append("</loc></url>");
            }
        } else {
            long count = repository.sitemapCount(group);
            if ((long) (page - 1) * SeoRepository.SITEMAP_PAGE_SIZE >= count) return Optional.empty();
            String prefix = "apps".equals(group) ? APP_PREFIX : BUNDLE_PREFIX;
            for (SeoRepository.SitemapEntry entry : repository.sitemapEntries(group, page)) {
                xml.append("<url><loc>").append(escape(baseUrl + prefix + entry.id()))
                        .append("</loc><lastmod>").append(entry.updatedAt().toLocalDate())
                        .append("</lastmod></url>");
            }
        }
        return Optional.of(xml.append("</urlset>").toString());
    }
}
