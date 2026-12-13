package es.ubu.batchdownloader.admin;

import com.fasterxml.jackson.databind.JsonNode;
import es.ubu.batchdownloader.identity.infrastructure.security.AccountPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** Expone el diagnóstico y la gestión de modelos a los administradores. */
@RestController
public class AdminSemanticController {
    private final SemanticStatusClient semantic;

    private final AdminAuditService audit;

    public AdminSemanticController(SemanticStatusClient semantic, AdminAuditService audit) {
        this.audit = audit;
        this.semantic = semantic;
    }

    @GetMapping("/api/v1/admin/semantic/overview")
    public ResponseEntity<JsonNode> overview() {
        SemanticStatusClient.Result result = semantic.get();
        return response(result);
    }

    @GetMapping("/api/v1/admin/semantic/models")
    public ResponseEntity<JsonNode> models() {
        return response(semantic.models());
    }

    @PostMapping(value = "/api/v1/admin/semantic/models", consumes = "application/zip")
    public ResponseEntity<JsonNode> upload(
            HttpServletRequest request,
            @RequestParam String version,
            @RequestParam(defaultValue = "") String queryPrefix,
            @RequestParam(defaultValue = "") String passagePrefix,
            @RequestParam double minimumSimilarity,
            @AuthenticationPrincipal AccountPrincipal principal) throws IOException {
        String actor = AdminActor.require(principal);
        if (request.getContentLengthLong() > 2L * 1024 * 1024 * 1024) {
            return ResponseEntity.status(413).build();
        }
        var result = semantic.upload(
                request.getInputStream(), version, queryPrefix, passagePrefix, minimumSimilarity);
        if (result.status() == 201) {
            audit.record(actor, "semantic.model.uploaded", "semantic_model",
                    result.body().path("id").asText(), Map.of());
        }
        return response(result);
    }

    @PostMapping("/api/v1/admin/semantic/models/{modelId}/activate")
    public ResponseEntity<JsonNode> activate(
            @PathVariable String modelId, @RequestParam boolean confirmed,
            @AuthenticationPrincipal AccountPrincipal principal) {
        String actor = AdminActor.require(principal);
        var result = semantic.activate(modelId, confirmed);
        if (result.status() == 202) {
            audit.record(actor, "semantic.model.activation_requested", "semantic_model",
                    modelId, Map.of());
        }
        return response(result);
    }

    private ResponseEntity<JsonNode> response(SemanticStatusClient.Result result) {
        return ResponseEntity.status(result.status()).body(result.body());
    }
}
