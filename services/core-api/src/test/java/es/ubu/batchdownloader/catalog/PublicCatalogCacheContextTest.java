package es.ubu.batchdownloader.catalog;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.convert.ApplicationConversionService;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.core.env.MapPropertySource;

/** Comprueba el registro real de la caché pública en el contenedor de Spring. */
class PublicCatalogCacheContextTest {
    @Test
    void retriesUnavailableSearchAndFacetsButReusesRecoveredResults() {
        var cache = new PublicCatalogCache(10, Duration.ofSeconds(15));
        var filters = List.of("editor", "semantic");
        var fallback = new CatalogDtos.AppSearchResponse(List.of(), 1, 12, 0, List.of(),
                "semantic", "lexical", null, null, "semantic_service_unavailable");
        var recovered = new CatalogDtos.AppSearchResponse(List.of(), 1, 12, 0, List.of(),
                "semantic", "semantic", "model", "index", null);

        assertThat(cache.get("apps", () -> "1", filters, () -> fallback)).isSameAs(fallback);
        assertThat(cache.get("apps", () -> "1", filters, () -> recovered)).isSameAs(recovered);
        assertThat(cache.get("apps", () -> "1", filters, () -> fallback)).isSameAs(recovered);

        var facets = new CatalogDtos.CatalogFacetsResponse(List.of(), List.of(),
                "semantic", "lexical", null, null, "semantic_index_unavailable");
        var ready = new CatalogDtos.CatalogFacetsResponse(List.of(), List.of(),
                "semantic", "semantic", "model", "index", null);
        assertThat(cache.get("facets", () -> "1", filters, () -> facets)).isSameAs(facets);
        assertThat(cache.get("facets", () -> "1", filters, () -> ready)).isSameAs(ready);
    }

    /** Verifica que Spring selecciona el constructor configurado con sus dos propiedades. */
    @Test
    void springCreatesPublicCatalogCacheWithConfiguredConstructor() {
        try (AnnotationConfigApplicationContext context = new AnnotationConfigApplicationContext()) {
            context.getBeanFactory().setConversionService(ApplicationConversionService.getSharedInstance());
            context.getEnvironment().getPropertySources().addFirst(new MapPropertySource(
                    "catalogCacheTest",
                    Map.of(
                            "app.catalog.cache-maximum-size", "512",
                            "app.catalog.cache-ttl", "15s")));
            context.register(PublicCatalogCache.class);
            context.refresh();

            assertThat(context.getBean(PublicCatalogCache.class)).isNotNull();
        }
    }
}
