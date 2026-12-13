package es.ubu.batchdownloader.admin;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import es.ubu.batchdownloader.admin.InstallerInspectionDtos.ManualInstallerInspection;
import es.ubu.batchdownloader.admin.WebsiteDiscoveryDtos.WebsiteAppDiscovery;
import es.ubu.batchdownloader.catalog.CatalogRepository;
import es.ubu.batchdownloader.identity.application.port.UserAccountStore;
import es.ubu.batchdownloader.identity.domain.UserRole;
import es.ubu.batchdownloader.identity.infrastructure.security.AccountPrincipal;
import es.ubu.batchdownloader.identity.infrastructure.security.SecurityConfig;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;

/**
 * Agrupa los escenarios de prueba de {@code AdminAppSecurityTest}.
 *
 * @author <a href="mailto:jgc1031@alu.ubu.es">José Gallardo Caballero</a>
 */
@WebMvcTest({AdminAppController.class, LinuxInstallAdminController.class, AdminScraperController.class,
        AdminSemanticController.class})
@Import({SecurityConfig.class, AdminAppService.class, AdminAuditWebConfiguration.class})
@TestPropertySource(properties = {
    "server.port=0",
    "server.servlet.session.cookie.secure=false",
    "spring.session.timeout=30m",
    "app.security.require-https=false",
    "app.auth.bcrypt-strength=4",
    "app.auth.hash-concurrency=2",
    "app.auth.hash-queue=20",
    "app.auth.hash-wait=2s"
})
class AdminAppSecurityTest {
    /**
     * Valor compartido que fija a p p  i d para el comportamiento del componente.
     */
    private static final String APP_ID = "00000000-0000-0000-0000-000000000001";

    /**
     * Dato compartido {@code mvc} para los escenarios de prueba.
     */
    @Autowired
    private MockMvc mvc;

    /**
     * Dato compartido {@code catalog} para los escenarios de prueba.
     */
    @MockitoBean
    private CatalogRepository catalog;

    /**
     * Dato compartido {@code adminApps} para los escenarios de prueba.
     */
    @MockitoBean
    private AdminAppRepository adminApps;

    /**
     * Dato compartido {@code audit} para los escenarios de prueba.
     */
    @MockitoBean
    private AdminAuditService audit;

    /**
     * Dato compartido {@code scraperClient} para los escenarios de prueba.
     */
    @MockitoBean
    private ScraperInternalClient scraperClient;

    @MockitoBean
    private AdminScraperRepository scraper;

    @MockitoBean
    private SemanticStatusClient semantic;

    /**
     * Dato compartido {@code users} para los escenarios de prueba.
     */
    @MockitoBean
    private UserAccountStore users;

    /**
     * Comprueba el escenario {@code inspectionEndpointsRequireAnAdministratorSession}.
     *
     * @throws Exception Si no puede completarse la operación bajo las condiciones requeridas.
     */
    @Test
    void inspectionEndpointsRequireAnAdministratorSession() throws Exception {
        mvc.perform(get(
                        "/api/v1/admin/apps/{appId}/manual-installer-inspections/current",
                        APP_ID))
                .andExpect(status().isUnauthorized());
    }

    /**
     * Comprueba el escenario {@code inspectionCreationRejectsAnAdministratorWithoutCsrf}.
     *
     * @throws Exception Si no puede completarse la operación bajo las condiciones requeridas.
     */
    @Test
    void inspectionCreationRejectsAnAdministratorWithoutCsrf() throws Exception {
        mvc.perform(post(
                        "/api/v1/admin/apps/{appId}/manual-installer-inspections",
                        APP_ID)
                .with(administrator())
                .contentType("application/json")
                .content(validRequest()))
                .andExpect(status().isForbidden());
        org.mockito.Mockito.verifyNoInteractions(audit);
    }

    @Test
    void rejectedAdminInputIsAuditedAfterSecurityAllowsTheRequest() throws Exception {
        mvc.perform(post("/api/v1/admin/apps/{appId}/manual-installer-inspections", APP_ID)
                .with(administrator()).with(csrf()).contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
        org.mockito.Mockito.verify(audit).record(anyString(),
                org.mockito.ArgumentMatchers.eq("admin.request.failed"),
                org.mockito.ArgumentMatchers.eq("admin-route"), org.mockito.ArgumentMatchers.eq(APP_ID),
                org.mockito.ArgumentMatchers.argThat(metadata -> metadata.get("status").equals(400)
                        && metadata.get("route").equals("/api/v1/admin/apps/{appId}/manual-installer-inspections")));
    }

    @Test
    void auditQueryRejectsUsersAndAllowsAdministrators() throws Exception {
        var user = new AccountPrincipal(UUID.randomUUID(), "regular-user", UserRole.USER);
        mvc.perform(get("/api/v1/admin/audit").with(authentication(
                new UsernamePasswordAuthenticationToken(user, null, user.getAuthorities()))))
                .andExpect(status().isForbidden());
        mvc.perform(get("/api/v1/admin/audit").with(administrator())).andExpect(status().isOk());
        org.mockito.Mockito.verify(scraper).audit(100);
    }

    /**
     * Comprueba el escenario {@code inspectionCreationAcceptsAnAdministratorWithCsrf}.
     *
     * @throws Exception Si no puede completarse la operación bajo las condiciones requeridas.
     */
    @Test
    void inspectionCreationAcceptsAnAdministratorWithCsrf() throws Exception {
        LocalDateTime now = LocalDateTime.now();
        when(scraperClient.createManualInstallerInspection(anyString(), any()))
                .thenReturn(new ManualInstallerInspection(
                        "00000000-0000-0000-0000-000000000002",
                        APP_ID,
                        "queued",
                        "queued",
                        0,
                        List.of(),
                        null,
                        null,
                        List.of(),
                        null,
                        null,
                        null,
                        now,
                        now,
                        now.plusHours(24)));

        mvc.perform(post(
                        "/api/v1/admin/apps/{appId}/manual-installer-inspections",
                        APP_ID)
                .with(administrator())
                .with(csrf())
                .contentType("application/json")
                .content(validRequest()))
                .andExpect(status().isAccepted());
    }

    /**
     * Comprueba el escenario {@code websiteDiscoveryCreationRequiresCsrf}.
     *
     * @throws Exception Si no puede completarse la operación bajo las condiciones requeridas.
     */
    @Test
    void websiteDiscoveryCreationRequiresCsrf() throws Exception {
        mvc.perform(post("/api/v1/admin/app-discoveries")
                .with(administrator())
                .contentType("application/json")
                .content(websiteDiscoveryRequest()))
                .andExpect(status().isForbidden());
    }

    /**
     * Comprueba el escenario {@code websiteDiscoveryCreationAcceptsAnAdministratorWithCsrf}.
     *
     * @throws Exception Si no puede completarse la operación bajo las condiciones requeridas.
     */
    @Test
    void websiteDiscoveryCreationAcceptsAnAdministratorWithCsrf() throws Exception {
        LocalDateTime now = LocalDateTime.now();
        when(scraperClient.createWebsiteAppDiscovery(any()))
                .thenReturn(new WebsiteAppDiscovery(
                        "00000000-0000-0000-0000-000000000003",
                        "queued",
                        "queued",
                        List.of(),
                        List.of("windows"),
                        null,
                        List.of(),
                        null,
                        null,
                        null,
                        now,
                        now,
                        now.plusHours(24)));

        mvc.perform(post("/api/v1/admin/app-discoveries")
                .with(administrator())
                .with(csrf())
                .contentType("application/json")
                .content(websiteDiscoveryRequest()))
                .andExpect(status().isAccepted());
    }

    @Test
    void linuxRecipeEndpointsRequireAdministratorAndCsrf() throws Exception {
        String sourceRef = "00000000-0000-0000-0000-000000000004";
        String path = "/api/v1/admin/apps/{appId}/linux/sources/{sourceRef}/profile";

        mvc.perform(get(path, APP_ID, sourceRef))
                .andExpect(status().isUnauthorized());
        mvc.perform(put(path, APP_ID, sourceRef)
                        .with(administrator())
                        .contentType("application/json")
                        .content("{\"expectedVersion\":0,\"status\":\"draft\",\"profile\":{}}"))
                .andExpect(status().isForbidden());

        when(scraperClient.writeLinuxProfile(any(UUID.class), any(UUID.class), any()))
                .thenReturn(JsonNodeFactory.instance.objectNode().put("version", 1));
        mvc.perform(put(path, APP_ID, sourceRef)
                        .with(administrator())
                        .with(csrf())
                        .contentType("application/json")
                        .content("{\"expectedVersion\":0,\"status\":\"draft\",\"profile\":{}}"))
                .andExpect(status().isOk());
    }

    @Test
    void descriptionRegenerationRequiresAdminCsrfAndValidScope() throws Exception {
        String path = "/api/v1/admin/scraper/descriptions/regenerate";
        mvc.perform(post(path).param("scope", "all").with(csrf()))
                .andExpect(status().isUnauthorized());
        AccountPrincipal user = new AccountPrincipal(UUID.randomUUID(), "user", UserRole.USER);
        mvc.perform(post(path).param("scope", "all").with(csrf()).with(authentication(
                UsernamePasswordAuthenticationToken.authenticated(user, "", user.getAuthorities()))))
                .andExpect(status().isForbidden());
        mvc.perform(post(path).param("scope", "all").with(administrator()))
                .andExpect(status().isForbidden());
        mvc.perform(post(path).with(csrf()).with(administrator()))
                .andExpect(status().isBadRequest());
        mvc.perform(post(path).param("scope", "invalid").with(csrf()).with(administrator()))
                .andExpect(status().isBadRequest());
        mvc.perform(post(path).param("scope", "all").param("after", "bad-uuid")
                .with(csrf()).with(administrator())).andExpect(status().isBadRequest());
        org.mockito.Mockito.verifyNoInteractions(scraperClient);
    }

    @Test
    void descriptionRegenerationForwardsCursorAndAuditsScope() throws Exception {
        UUID after = UUID.fromString("00000000-0000-0000-0000-000000000002");
        when(scraperClient.regenerateDescriptions("manual", after))
                .thenReturn(new ScraperInternalClient.ContentEnqueueResult(2, 1, 1, null));
        mvc.perform(post("/api/v1/admin/scraper/descriptions/regenerate")
                .param("scope", "manual").param("after", after.toString())
                .with(csrf()).with(administrator())).andExpect(status().isAccepted());
        org.mockito.Mockito.verify(audit).record(
                "00000000-0000-0000-0000-000000000099", "scraper.description.regenerate",
                "scraper", "descriptions", java.util.Map.of(
                        "scope", "manual", "matched", 2, "enqueued", 1, "alreadyActive", 1));
    }

    @Test
    void semanticModelsRequireAdminAndCsrfAndAuditSuccessfulChanges() throws Exception {
        String path = "/api/v1/admin/semantic/models";
        String activate = path + "/current/activate";
        mvc.perform(get(path)).andExpect(status().isUnauthorized());
        mvc.perform(post(path).contentType("application/zip").with(administrator()))
                .andExpect(status().isForbidden());
        mvc.perform(post(activate).param("confirmed", "true").with(administrator()))
                .andExpect(status().isForbidden());
        org.mockito.Mockito.verifyNoInteractions(semantic);

        var body = JsonNodeFactory.instance.objectNode().put("id", "sample");
        when(semantic.upload(any(), org.mockito.ArgumentMatchers.eq("E5"),
                org.mockito.ArgumentMatchers.eq("query: "), org.mockito.ArgumentMatchers.eq(""),
                org.mockito.ArgumentMatchers.eq(0.82)))
                .thenReturn(new SemanticStatusClient.Result(201, body));
        when(semantic.activate("current", true))
                .thenReturn(new SemanticStatusClient.Result(202, body));
        mvc.perform(post(path).contentType("application/zip").content(new byte[] {80, 75})
                        .param("version", "E5").param("minimumSimilarity", "0.82")
                        .param("queryPrefix", "query: ").with(csrf()).with(administrator()))
                .andExpect(status().isCreated());
        mvc.perform(post(activate).param("confirmed", "true").with(csrf()).with(administrator()))
                .andExpect(status().isAccepted());
        String actor = "00000000-0000-0000-0000-000000000099";
        org.mockito.Mockito.verify(audit).record(actor, "semantic.model.uploaded",
                "semantic_model", "sample", java.util.Map.of());
        org.mockito.Mockito.verify(audit).record(actor, "semantic.model.activation_requested",
                "semantic_model", "current", java.util.Map.of());
    }

    @Test
    void oldAdministratorSessionsRequireAuthenticationAgain() throws Exception {
        var account = es.ubu.batchdownloader.identity.domain.UserAccount.bootstrapAdmin(
                "admin", "admin", "admin@example.test", "admin@example.test", "test-hash", Instant.EPOCH);
        var principal = AccountPrincipal.from(account);
        account.changePassword("rotated-test-hash", Instant.EPOCH.plusSeconds(1));
        when(users.findById(account.id())).thenReturn(java.util.Optional.of(account));
        mvc.perform(get("/api/v1/admin/audit").with(authentication(
                        UsernamePasswordAuthenticationToken.authenticated(principal, null, principal.getAuthorities()))))
                .andExpect(status().isUnauthorized());
    }

    private RequestPostProcessor administrator() {
        var account = es.ubu.batchdownloader.identity.domain.UserAccount.bootstrapAdmin(
                "admin", "admin", "admin@example.test", "admin@example.test", "test-hash", Instant.EPOCH);
        UUID administratorId = UUID.fromString("00000000-0000-0000-0000-000000000099");
        when(users.findById(administratorId)).thenReturn(java.util.Optional.of(account));
        AccountPrincipal principal = new AccountPrincipal(administratorId, "admin", UserRole.ADMIN, 1);
        return authentication(UsernamePasswordAuthenticationToken.authenticated(
                principal, "", principal.getAuthorities()));
    }

    /**
     * Ejecuta valid request y comunica su resultado manteniendo las reglas del componente.
     */
    private String validRequest() {
        return """
                {
                  "installerUrls":{
                    "windows":"https://downloads.example.test/App.exe",
                    "macos":null,
                    "linux":"https://downloads.example.test/app.AppImage"
                  },
                  "sourcePageUrl":"https://example.test/download"
                }
                """;
    }

    /**
     * Ejecuta website discovery request y comunica su resultado manteniendo las reglas del
     * componente.
     */
    private String websiteDiscoveryRequest() {
        return """
                {
                  "officialUrl":"https://example.test/product",
                  "installerUrls":{
                    "windows":"https://downloads.example.test/Product.exe",
                    "macos":null,
                    "linux":null
                  }
                }
                """;
    }
}
