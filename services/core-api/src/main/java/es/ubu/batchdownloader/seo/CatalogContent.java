package es.ubu.batchdownloader.seo;

import es.ubu.batchdownloader.catalog.CatalogDtos.DownloadOption;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Stream;

/** Datos públicos del desplegable y enlaces del catálogo para el HTML anterior a React. */
record CatalogContent(String language, String heading, String intro, List<String> installers) {
    private static final Map<String, String> SYSTEMS = Map.of("windows", "Windows", "linux", "Linux", "macos", "macOS");

    record Filter(String key, String title) {
        boolean platform() { return SYSTEMS.containsKey(key); }
        String path() { return "/catalog?" + (platform() ? "os=" : "tag=") + key + "&status=available"; }
    }

    // Solo selecciones estables de la interfaz existente, sin búsquedas ni combinaciones libres.
    static final List<Filter> FILTERS = List.of(
            new Filter("windows", "Programas para Windows"), new Filter("linux", "Aplicaciones para Linux"),
            new Filter("macos", "Aplicaciones para macOS"), new Filter("browser", "Navegadores web"),
            new Filter("editor", "Editores"), new Filter("multimedia", "Programas multimedia"));

    static String listingHtml(List<SeoRepository.Entry> entries) {
        var result = new StringBuilder("<ul>");
        for (var entry : entries) {
            result.append("<li><a href=\"").append(SeoService.APP_PREFIX).append(entry.id()).append("\">")
                    .append(SeoService.escape(entry.name())).append("</a></li>");
        }
        return result.append("</ul>").toString();
    }

    static CatalogContent app(SeoRepository.Application app, boolean english, SeoRepository repository,
            Map<String, Object> schema) {
        List<DownloadOption> options = repository.options(app);
        var systems = options.stream().map(DownloadOption::operatingSystem).filter(Objects::nonNull)
                .map(SYSTEMS::get).filter(Objects::nonNull).distinct().toList();
        if (!systems.isEmpty()) schema.put("operatingSystem", systems);
        // La versión de catálogo puede ser más reciente que cualquier instalador validado.
        String version = options.stream().map(DownloadOption::version).filter(CatalogContent::present)
                .findFirst().orElse(null);
        if (version != null) schema.put("softwareVersion", version);
        var formats = options.stream().map(DownloadOption::extension).filter(CatalogContent::present).distinct().toList();
        if (!formats.isEmpty()) schema.put("fileFormat", formats);
        String heading = (options.isEmpty() ? "" : english ? "Download " : "Descargar ") + app.name();
        if (!systems.isEmpty()) heading += (english ? " for " : " para ") + String.join(", ", systems);
        String intro = join(app.publisher(), version, String.join(", ", formats));
        String description = english ? app.englishDescription() : present(app.description()) ? app.description()
                : "Consulta la disponibilidad y procedencia de los instaladores de " + app.name() + ".";
        List<String> installers = options.stream().map(o -> join(o.filename(), o.operatingSystem(),
                o.architecture(), o.version(), o.finalDomain())).filter(CatalogContent::present).distinct().toList();
        return new CatalogContent(english ? "en" : "es", heading, join(intro, description), installers);
    }

    private static boolean present(String text) { return text != null && !text.isBlank(); }

    private static String join(String... values) {
        return String.join(" · ", Stream.of(values).filter(CatalogContent::present).toList());
    }

    String html() {
        var result = new StringBuilder();
        if (!installers.isEmpty()) {
            result.append("<h2>").append(language.equals("en") ? "Installers" : "Instaladores").append("</h2><ul>");
            for (String installer : installers) result.append("<li>").append(SeoService.escape(installer)).append("</li>");
            result.append("</ul>");
        }
        return result.toString();
    }
}
