package es.ubu.batchdownloader.admin;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.NullNode;
import es.ubu.batchdownloader.common.BadRequestException;
import es.ubu.batchdownloader.common.ConflictException;
import es.ubu.batchdownloader.common.http.InternalHttpExecutor;
import es.ubu.batchdownloader.common.http.InternalHttpRequest;
import es.ubu.batchdownloader.common.http.InternalHttpResponse;
import es.ubu.batchdownloader.common.http.InternalHttpTransportException;
import es.ubu.batchdownloader.common.http.JdkInternalHttpExecutor;
import es.ubu.batchdownloader.common.http.MeteredInternalHttpExecutor;
import es.ubu.batchdownloader.common.http.ServiceTokenInternalHttpExecutor;
import es.ubu.batchdownloader.common.http.TimeoutInternalHttpExecutor;
import io.micrometer.core.instrument.MeterRegistry;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Component;

/** Consulta el estado y gestiona los modelos locales desde administración. */
@Component
public class SemanticStatusClient {
    private static final String MODELS = "/internal/v1/semantic/models";
    private static final Duration UPLOAD_TIMEOUT = Duration.ofMinutes(30);
    private final InternalHttpExecutor executor;
    private final InternalHttpExecutor uploadExecutor;
    private final ObjectMapper objectMapper;
    private final String serviceUrl;

    @Autowired
    public SemanticStatusClient(
            ObjectMapper objectMapper,
            @Value("${app.semantic-service-url}") String serviceUrl,
            @Value("${app.semantic-internal-service-token}") String internalServiceToken,
            @Value("${app.semantic-request-timeout}") Duration requestTimeout,
            @Nullable MeterRegistry registry) {
        this(
                objectMapper,
                serviceUrl,
                instrumentedExecutor(internalServiceToken, requestTimeout, registry),
                instrumentedExecutor(internalServiceToken, UPLOAD_TIMEOUT, registry));
    }

    SemanticStatusClient(
            HttpClient httpClient,
            ObjectMapper objectMapper,
            String serviceUrl,
            String internalServiceToken,
            Duration requestTimeout) {
        this(
                objectMapper,
                serviceUrl,
                executor(httpClient, internalServiceToken, requestTimeout),
                executor(httpClient, internalServiceToken, UPLOAD_TIMEOUT));
    }

    private SemanticStatusClient(
            ObjectMapper objectMapper,
            String serviceUrl,
            InternalHttpExecutor executor,
            InternalHttpExecutor uploadExecutor) {
        this.uploadExecutor = uploadExecutor;
        this.executor = executor;
        this.objectMapper = objectMapper;
        this.serviceUrl = trimTrailingSlashes(serviceUrl);
    }

    public Result get() {
        InternalHttpRequest request = new InternalHttpRequest(
                "semantic",
                "status",
                "GET",
                URI.create(serviceUrl + "/semantic/health"),
                null);
        return execute(executor, request);
    }

    public Result models() {
        return execute(executor, new InternalHttpRequest(
                "semantic", "models", "GET", URI.create(serviceUrl + MODELS), null));
    }

    public Result upload(InputStream stream, String version, String queryPrefix,
            String passagePrefix, double minimumSimilarity) {
        String query = "?version=" + URLEncoder.encode(version, StandardCharsets.UTF_8)
                + "&queryPrefix=" + URLEncoder.encode(queryPrefix, StandardCharsets.UTF_8)
                + "&passagePrefix=" + URLEncoder.encode(passagePrefix, StandardCharsets.UTF_8)
                + "&minimumSimilarity=" + minimumSimilarity;
        return execute(uploadExecutor, new InternalHttpRequest(
                "semantic", "upload", "POST", URI.create(serviceUrl + MODELS + query), null)
                .withHeader("Content-Type", "application/zip")
                .withStream(stream));
    }

    public Result activate(String id, boolean confirmed) {
        if (!confirmed || !id.matches("current|[a-f0-9]{64}")) {
            throw new BadRequestException("invalid_activation", "Confirma un modelo disponible.");
        }
        return execute(executor, new InternalHttpRequest(
                "semantic", "activate", "POST",
                URI.create(serviceUrl + MODELS + "/" + id + "/activate?confirmed=true"), null));
    }

    private Result execute(InternalHttpExecutor transport, InternalHttpRequest request) {
        try {
            InternalHttpResponse response = transport.execute(request);
            if (response.statusCode() == 401) {
                throw unavailable("semantic_status_internal_unauthorized");
            }
            JsonNode body = response.body().isBlank()
                    ? NullNode.getInstance()
                    : objectMapper.readTree(response.body());
            return new Result(response.statusCode(), body == null ? NullNode.getInstance() : body);
        } catch (InternalHttpTransportException exception) {
            throw unavailable(exception.interrupted()
                    ? "semantic_status_interrupted"
                    : "semantic_status_unavailable");
        } catch (IOException | IllegalArgumentException _) {
            throw unavailable("semantic_status_unavailable");
        }
    }

    private static String trimTrailingSlashes(String value) {
        int end = value.length();
        while (end > 0 && value.charAt(end - 1) == '/') {
            end--;
        }
        return value.substring(0, end);
    }

    private static InternalHttpExecutor executor(
            HttpClient client,
            String token,
            Duration timeout) {
        InternalHttpExecutor result = new JdkInternalHttpExecutor(client);
        result = new ServiceTokenInternalHttpExecutor(result, token);
        return new TimeoutInternalHttpExecutor(result, timeout);
    }

    private static InternalHttpExecutor instrumentedExecutor(
            String token,
            Duration timeout,
            MeterRegistry registry) {
        InternalHttpExecutor result = executor(
                HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build(),
                token,
                timeout);
        return registry == null ? result : new MeteredInternalHttpExecutor(result, registry);
    }

    private static ConflictException unavailable(String code) {
        return new ConflictException(
                code,
                "No se pudo consultar el estado de IA semántica.");
    }

    public record Result(int status, JsonNode body) {}
}
