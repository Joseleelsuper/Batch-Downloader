package es.ubu.batchdownloader.admin;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import es.ubu.batchdownloader.common.BadRequestException;
import es.ubu.batchdownloader.common.ConflictException;
import java.io.ByteArrayInputStream;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class SemanticStatusClientTest {
    private HttpServer server;

    @AfterEach
    void stopServer() {
        if (server != null) server.stop(0);
    }

    @Test
    void forwardsServiceTokenAndReadsHealthStatus() throws Exception {
        AtomicReference<String> token = new AtomicReference<>();
        AtomicReference<String> path = new AtomicReference<>();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/semantic/health", exchange -> {
            token.set(exchange.getRequestHeaders().getFirst("X-Internal-Service-Token"));
            path.set(exchange.getRequestURI().getPath());
            byte[] body = "{\"status\":\"ok\",\"searchReady\":true}".getBytes();
            exchange.sendResponseHeaders(200, body.length);
            exchange.getResponseBody().write(body);
            exchange.close();
        });
        server.start();

        SemanticStatusClient.Result result = client().get();

        assertThat(result.status()).isEqualTo(200);
        assertThat(result.body().path("searchReady").asBoolean()).isTrue();
        assertThat(token).hasValue("internal-secret");
        assertThat(path).hasValue("/semantic/health");
    }

    @Test
    void sanitizesInternalAuthorizationFailure() {
        server = createServer(401);
        SemanticStatusClient semanticClient = client();

        assertThatThrownBy(semanticClient::get)
                .isInstanceOf(ConflictException.class)
                .extracting(exception -> ((ConflictException) exception).code())
                .isEqualTo("semantic_status_internal_unauthorized");
    }

    @Test
    void streamsZipAndKeepsPrefixesAndToken() throws Exception {
        byte[] zip = {80, 75, 0, -1, 120};
        AtomicReference<byte[]> bytes = new AtomicReference<>();
        AtomicReference<String> query = new AtomicReference<>();
        AtomicReference<String> token = new AtomicReference<>();
        AtomicReference<String> type = new AtomicReference<>();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/v1/semantic/models", exchange -> {
            bytes.set(exchange.getRequestBody().readAllBytes());
            query.set(exchange.getRequestURI().getRawQuery());
            token.set(exchange.getRequestHeaders().getFirst("X-Internal-Service-Token"));
            type.set(exchange.getRequestHeaders().getFirst("Content-Type"));
            byte[] body = "{\"id\":\"test\"}".getBytes();
            exchange.sendResponseHeaders(201, body.length);
            exchange.getResponseBody().write(body);
            exchange.close();
        });
        server.start();
        var result = client().upload(new ByteArrayInputStream(zip), "E5+A", "query: ", "", 0.82);
        assertThat(result.status()).isEqualTo(201);
        assertThat(bytes.get()).isEqualTo(zip);
        assertThat(token).hasValue("internal-secret");
        assertThat(type).hasValue("application/zip");
        assertThat(query.get()).isEqualTo(
                "version=E5%2BA&queryPrefix=query%3A+&passagePrefix=&minimumSimilarity=0.82");
    }

    @Test
    void requiresConfirmationAndValidModelIdentifier() {
        server = createServer(202);
        var semantic = client();
        assertThatThrownBy(() -> semantic.activate("current", false))
                .isInstanceOf(BadRequestException.class);
        assertThatThrownBy(() -> semantic.activate("../path", true))
                .isInstanceOf(BadRequestException.class);
        assertThat(semantic.activate("current", true).status()).isEqualTo(202);
    }

    private HttpServer createServer(int status) {
        try {
            HttpServer value = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            value.createContext("/", exchange -> {
                byte[] body = "{}".getBytes();
                exchange.sendResponseHeaders(status, body.length);
                exchange.getResponseBody().write(body);
                exchange.close();
            });
            value.start();
            server = value;
            return value;
        } catch (Exception exception) {
            throw new AssertionError(exception);
        }
    }

    private SemanticStatusClient client() {
        return new SemanticStatusClient(
                HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(1)).build(),
                new ObjectMapper(),
                "http://127.0.0.1:" + server.getAddress().getPort(),
                "internal-secret",
                Duration.ofSeconds(2));
    }
}
