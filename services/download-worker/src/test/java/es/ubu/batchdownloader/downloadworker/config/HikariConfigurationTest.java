package es.ubu.batchdownloader.downloadworker.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.util.Properties;
import org.junit.jupiter.api.Test;

/**
 * Verifica el formato de timeout que Hikari puede enlazar desde las propiedades del worker.
 *
 * @since 0.1.0
 * @version 0.1.0
 * @category Pruebas de procesamiento y capacidad
 */
class HikariConfigurationTest {

    /**
     * Comprueba que la espera de conexión sea configurable y la validación siga en milisegundos.
     */
    @Test
    void hikariConnectionTimeoutUsesWorkerSetting() throws IOException {
        Properties properties = new Properties();
        try (InputStream input = HikariConfigurationTest.class.getResourceAsStream("/application.properties")) {
            assertThat(input).isNotNull();
            properties.load(input);
        }

        assertThat(properties.getProperty("spring.datasource.hikari.connection-timeout"))
                .isEqualTo("${DOWNLOAD_WORKER_DB_POOL_TIMEOUT}");
        assertThat(properties.getProperty("spring.datasource.hikari.validation-timeout"))
                .matches("[0-9]+");
    }
}
