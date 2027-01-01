package es.ubu.batchdownloader.bundle;

import es.ubu.batchdownloader.common.NotFoundException;
import java.util.Locale;
import java.util.Optional;
import java.util.UUID;

/**
 * Comparte normalización de tipo, visibilidad, slug e identidades del flujo administrativo de
 * bundles.
 *
 * @since 0.1.0
 * @version 0.1.0
 * @category Bundles
 */
public final class BundleValues {
    static final int MAX_BUNDLE_APPS = 100;

    /**
     * Impide instancias del conjunto de normalizaciones estáticas.
     */
    private BundleValues() {}

    /**
     * Conserva community o user y utiliza official para cualquier otro valor.
     *
     * @param type Tipo de bundle; null o blanco no filtra. La consulta pública trata community como
     *     community o user.
     * @return tipo persistible del flujo administrativo.
     */
    static String normalizedType(String type) {
        return "community".equals(type) || "user".equals(type) ? type : "official";
    }

    /**
     * Conserva private o public y utiliza official para cualquier otro valor.
     *
     * @param visibility Visibilidad public, private u official; las ediciones personales solo
     *     admiten public o private.
     * @return visibilidad persistible del flujo administrativo.
     */
    static String normalizedVisibility(String visibility) {
        return "private".equals(visibility) || "public".equals(visibility)
                ? visibility
                : "official";
    }

    /**
     * Reduce el texto a letras ASCII minúsculas, dígitos y grupos de guiones; usa bundle-UUID
     * cuando no queda contenido.
     *
     * @param value Texto de entrada que se normaliza según el contrato de la operación.
     * @return slug normalizado que aún debe comprobarse contra colisiones.
     */
    static String normalizeSlug(String value) {
        String slug = value.toLowerCase(Locale.ROOT)
                .replaceAll("[^a-z0-9]+", "-")
                .replaceAll("(^-|-$)", "");
        return slug.isBlank() ? "bundle-" + UUID.randomUUID() : slug;
    }

    /** Solo admite UUID completos, sin las formas abreviadas que acepta UUID.fromString. */
    public static Optional<UUID> parseId(String publicId) {
        if (publicId == null || publicId.length() != 36) return Optional.empty();
        try {
            UUID id = UUID.fromString(publicId);
            return id.toString().equalsIgnoreCase(publicId) ? Optional.of(id) : Optional.empty();
        } catch (IllegalArgumentException exception) {
            return Optional.empty();
        }
    }

    /** Un identificador inválido recibe el mismo 404 que un bundle inexistente. */
    public static UUID requireId(String publicId) {
        return parseId(publicId).orElseThrow(() -> new NotFoundException("bundle_not_found", "El bundle no existe."));
    }

    /**
     * Representa la ausencia de un filtro con null, sin recortar los textos presentes.
     *
     * @param value Texto de entrada que se normaliza según el contrato de la operación.
     * @return valor original no blanco o null.
     */
    static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }
}
