"""Pruebas unitarias de la política operativa de Compose."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts import compose_health, init_env


def daemon(service: str, health: str = "healthy") -> compose_health.ServiceStatus:
    """Crea un daemon simulado."""
    return compose_health.ServiceStatus(service, "running", health, 0, "Up")


def completed_job(service: str, exit_code: int = 0) -> compose_health.ServiceStatus:
    """Crea un job finalizado simulado."""
    return compose_health.ServiceStatus(service, "exited", "", exit_code, "Exited")


class ComposeHealthTest(unittest.TestCase):
    """Cubre agregación, jobs, parsing, ciclos y paridad."""

    def baseline(self) -> dict[str, compose_health.ServiceStatus]:
        return {service: daemon(service) for service in compose_health.CAPABILITIES["base"]}

    def test_baseline_failure_is_critical(self) -> None:
        statuses = self.baseline()
        statuses["mysql"] = daemon("mysql", "unhealthy")

        state, problems = compose_health.capability_readiness(
            "base", statuses, required=True
        )

        self.assertEqual("failed", state)
        self.assertEqual("mysql", compose_health.root_problem(problems))

    def test_optional_failure_is_degraded(self) -> None:
        statuses = {service: daemon(service) for service in compose_health.CAPABILITIES["semantic"]}
        statuses["postgres"] = daemon("postgres", "unhealthy")

        state, _problems = compose_health.capability_readiness(
            "semantic", statuses, required=False
        )

        self.assertEqual("degraded", state)

    def test_running_without_health_is_starting(self) -> None:
        self.assertEqual(
            "starting",
            compose_health.service_readiness("core-api", {"core-api": daemon("core-api", "")}),
        )

    def test_java_volume_preparation_blocks_downloads_until_successful(self) -> None:
        statuses = {service: daemon(service) for service in compose_health.CAPABILITIES["downloads"]}
        for service in compose_health.JOBS & statuses.keys():
            statuses[service] = completed_job(service)
        statuses["java-data-init"] = completed_job("java-data-init", 1)

        state, problems = compose_health.capability_readiness("downloads", statuses, required=True)
        self.assertEqual("failed", state)
        self.assertEqual("java-data-init", compose_health.root_problem(problems))

        statuses["java-data-init"] = completed_job("java-data-init")
        self.assertEqual(
            ("ready", []),
            compose_health.capability_readiness("downloads", statuses, required=True),
        )

    def test_job_requires_successful_completion(self) -> None:
        self.assertEqual(
            "ready",
            compose_health.service_readiness(
                "minio-init", {"minio-init": completed_job("minio-init")}
            ),
        )
        self.assertEqual(
            "failed",
            compose_health.service_readiness(
                "minio-init", {"minio-init": completed_job("minio-init", 2)}
            ),
        )

    def test_semantic_capability_requires_healthy_service(self) -> None:
        statuses = {
            service: daemon(service)
            for service in compose_health.CAPABILITIES["semantic"]
        }
        statuses["semantic-service"] = daemon("semantic-service", "unhealthy")

        state, problems = compose_health.capability_readiness(
            "semantic", statuses, required=False
        )

        self.assertEqual("degraded", state)
        self.assertEqual(["semantic-service"], problems)

    def test_parse_ps_accepts_json_lines(self) -> None:
        output = (
            '{"Service":"mysql","State":"running","Health":"healthy","ExitCode":0}\n'
            '{"Service":"minio-init","State":"exited","Health":"","ExitCode":0}\n'
        )

        statuses = compose_health.parse_ps_output(output)

        self.assertEqual("healthy", statuses["mysql"].health)
        self.assertEqual(0, statuses["minio-init"].exit_code)

    def test_local_semantic_capability_requires_model_even_when_api_is_healthy(self) -> None:
        rows = (
            '{"Service":"semantic-service","State":"running","Health":"healthy","ExitCode":0}\n'
        )
        env_file = compose_health.REPOSITORY_ROOT / ".env"
        with mock.patch.object(compose_health, "run_command", side_effect=[
            SimpleNamespace(returncode=0, stdout=rows), SimpleNamespace(returncode=1),
        ]):
            statuses = compose_health.runtime_status(compose_health.COMPOSE_FILES["local"], env_file)

        self.assertEqual("failed", compose_health.service_readiness("semantic-service", statuses))

    def test_only_local_compose_allows_the_optional_model_setting(self) -> None:
        configuration = {"services": {"semantic-service": {
            "environment": {"SEMANTIC_MODEL_OPTIONAL": "true"},
        }}}
        self.assertEqual([], compose_health.validate_ghcr_environment(configuration, "local"))
        self.assertTrue(compose_health.validate_ghcr_environment(configuration))

    def test_cycle_detection_returns_the_dependency_chain(self) -> None:
        cycles = compose_health.graph_cycles({"a": {"b"}, "b": {"a"}})

        self.assertEqual([["a", "b", "a"]], cycles)

    def test_blocked_descendants_follow_compose_dependencies(self) -> None:
        services = {
            "mysql": {},
            "scraper-api": {"depends_on": {"mysql": {}}},
            "core-api": {"depends_on": {"scraper-api": {}}},
            "webapp": {"depends_on": {"core-api": {}}},
            "rabbitmq": {},
        }

        blocked = compose_health.blocked_descendants(
            "mysql",
            ["mysql", "scraper-api", "core-api", "webapp", "rabbitmq"],
            services,
        )

        self.assertEqual(["core-api", "scraper-api", "webapp"], blocked)

    def test_start_evaluates_base_after_auxiliary_compose_error(self) -> None:
        arguments = SimpleNamespace(
            deployment="local",
            env_file=".env",
            no_build=True,
            require=[],
            timeout=30,
        )
        compose_error = SimpleNamespace(returncode=1, stdout="", stderr="auxiliary failed")
        with (
            mock.patch.object(compose_health, "validate_all", return_value=[]),
            mock.patch.object(
                compose_health,
                "render_compose",
                return_value={"services": {}},
            ),
            mock.patch.object(compose_health, "run_command", return_value=compose_error),
            mock.patch.object(compose_health, "wait_for_required", return_value=0) as wait,
        ):
            result = compose_health.command_start(arguments)

        self.assertEqual(0, result)
        wait.assert_called_once()

    def test_wait_timeout_returns_failure(self) -> None:
        with (
            mock.patch.object(compose_health.time, "monotonic", side_effect=[0.0, 2.0]),
            mock.patch.object(compose_health, "print_report"),
            mock.patch.object(compose_health, "print_diagnostics"),
        ):
            result = compose_health.wait_for_required(
                compose_health.COMPOSE_FILES["local"],
                compose_health.REPOSITORY_ROOT / ".env",
                {},
                {"base"},
                1,
            )

        self.assertEqual(1, result)

    def test_redact_includes_secrets_from_rendered_service_environment(self) -> None:
        services = {
            "core-api": {
                "environment": {
                    "CORE_API_ADMIN_PASSWORD": "not-for-logs",
                    "VISIBLE_SETTING": "public",
                }
            }
        }

        output = compose_health.redact(
            "password=not-for-logs VISIBLE_SETTING=public",
            compose_health.REPOSITORY_ROOT / "missing.env",
            services,
        )

        self.assertEqual("password=*** VISIBLE_SETTING=public", output)

    def test_parity_reports_changed_health_topology(self) -> None:
        local = {
            "services": {
                "core-api": {
                    "depends_on": {},
                    "healthcheck": {"test": ["CMD", "true"]},
                    "restart": "unless-stopped",
                },
            }
        }
        ghcr = {
            "services": {
                "core-api": {
                    "depends_on": {},
                    "healthcheck": {"test": ["CMD", "false"]},
                    "restart": "unless-stopped",
                }
            }
        }

        errors = compose_health.validate_parity(local, ghcr)

        self.assertIn("paridad:core-api: configuración funcional distinta", errors)

    def test_parity_allows_embedded_production_configs(self) -> None:
        local = {
            "services": {
                "minio-init": {
                    "volumes": ["./docker/minio/init.sh:/config/init.sh:ro"],
                },
                "rabbitmq": {
                    "volumes": [{
                        "type": "bind",
                        "source": "./docker/rabbitmq/privacy-healthcheck.sh",
                        "target": "/etc/rabbitmq/privacy-healthcheck.sh",
                        "read_only": True,
                    }],
                },
            }
        }
        ghcr = {
            "services": {
                "minio-init": {
                    "configs": [
                        {"source": "minio_init", "target": "/config/init.sh"}
                    ],
                },
                "rabbitmq": {
                    "configs": [{
                        "source": "rabbitmq_privacy_healthcheck",
                        "target": "/etc/rabbitmq/privacy-healthcheck.sh",
                    }],
                },
            }
        }

        errors = compose_health.validate_parity(local, ghcr)

        self.assertEqual([], errors)

    def test_parity_allows_independent_environment_but_rejects_port_changes(self) -> None:
        local = {"services": {
            "core-api": {"environment": {"SETTING": "local"}, "ports": [8080]},
        }}
        ghcr = {"services": {
            "core-api": {"environment": {"SETTING": "production"}, "ports": [8080]},
        }}
        self.assertEqual([], compose_health.validate_parity(local, ghcr))
        ghcr["services"]["core-api"]["ports"] = [9090]
        self.assertIn("paridad:core-api: configuración funcional distinta",
                      compose_health.validate_parity(local, ghcr))

    def test_ghcr_environment_requires_root_variables_without_defaults(self) -> None:
        for value in ("literal", "${SETTING}", "${SETTING:-default}", None):
            with self.subTest(value=value):
                self.assertTrue(compose_health.validate_ghcr_environment({"services": {
                    "core-api": {"environment": {"SETTING": value}},
                }}))
        self.assertEqual([], compose_health.validate_ghcr_environment({"services": {
            "core-api": {"environment": {"SETTING": "${SETTING?}"}},
        }}))
        self.assertEqual([], compose_health.validate_ghcr_environment({"services": {
            "core-api": {"environment": {"SETTING": "${SETTING:?}"}},
        }}))
        self.assertTrue(compose_health.validate_ghcr_environment({"services": {
            "core-api": {"env_file": ["service.env"]},
        }}))

    def test_only_scrapers_can_default_web_search_to_off(self) -> None:
        key = "SCRAPER_LLM_OPENAI_WEB_SEARCH_ENABLED"
        for service in ("scraper-api", "scraper-scheduler", "core-api"):
            for default in ("false", "true"):
                setting = "${%s:-%s}" % (key, default)
                config = {"services": {service: {"environment": {key: setting}}}}
                for deployment in ("local", "ghcr"):
                    errors = compose_health.validate_ghcr_environment(config, deployment)
                    self.assertEqual(bool(errors), service == "core-api" or default != "false")

    def test_local_environment_requires_service_files_and_explicit_shared_variables(self) -> None:
        configuration = {"services": {"core-api": {
            "env_file": [{"path": "services/core-api/.env", "required": True}],
            "environment": {"MYSQL_PASSWORD": "${MYSQL_PASSWORD?}"},
        }}}
        self.assertEqual([], compose_health.validate_ghcr_environment(configuration, "local"))
        configuration["services"]["core-api"]["env_file"][0]["required"] = False
        self.assertTrue(compose_health.validate_ghcr_environment(configuration, "local"))
        configuration["services"]["core-api"]["env_file"][0] = {
            "path": "services/core-api/sample.example", "required": True,
        }
        self.assertTrue(compose_health.validate_ghcr_environment(configuration, "local"))

    def test_private_h2_passwords_are_not_rotated_by_compose(self) -> None:
        """Impide reintroducir secretos externos para los H2 persistentes privados."""
        services = {
            "NOTIFICATION_SERVICE_INBOX_PASSWORD": (
                "services/notification-service/src/main/resources/application.properties"
            ),
        }
        compose_sources = [
            path.read_text(encoding="utf-8")
            for path in compose_health.COMPOSE_FILES.values()
        ]
        with tempfile.TemporaryDirectory() as root:
            generated = init_env.global_settings(Path(root))

        for setting, properties_path in services.items():
            for compose_source in compose_sources:
                self.assertNotIn(f"{setting}: ${{{setting}}}", compose_source)
            self.assertNotIn(setting, generated.keys())
            properties = (
                compose_health.REPOSITORY_ROOT / properties_path
            ).read_text(encoding="utf-8")
            self.assertIn(f"spring.datasource.password=${{{setting}:}}", properties)


if __name__ == "__main__":
    unittest.main()
