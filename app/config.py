"""Application configuration.

All settings are read from environment variables with sensible defaults.
Never hardcode credentials or infrastructure details — use env vars.
"""

import os
from dataclasses import dataclass, field


def _validate_environment(value: str) -> str:
    """Valida que ENVIRONMENT sea uno de dev/hml/prod.

    Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.3

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    val = value.lower().strip()
    if val not in ("dev", "hml", "prod"):
        raise RuntimeError(
            f"ENVIRONMENT invalid or missing: {value!r}. "
            "Must be 'dev', 'hml' or 'prod'. Configure via .env or compose."
        )
    return val


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from environment variables.

    # Cyclomatic complexity: 1 (no branching)
    # Algorithmic complexity: O(1)
    """

    environment: str = field(
        # Accepts ENVIRONMENT (server-wide) or LCOH_ENVIRONMENT (legacy).
        # Fails fast at boot if not properly set.
        default_factory=lambda: _validate_environment(
            os.environ.get("ENVIRONMENT") or os.environ.get("LCOH_ENVIRONMENT") or ""
        )
    )
    database_url: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_DATABASE_URL",
            "postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db",
        )
    )
    migration_database_url: str = field(
        # Prefers LCOH_MIGRATION_DATABASE_URL (owner role for DDL).
        # Falls back to LCOH_DATABASE_URL so existing setups keep working
        # without any additional configuration.
        default_factory=lambda: os.environ.get(
            "LCOH_MIGRATION_DATABASE_URL",
            os.environ.get(
                "LCOH_DATABASE_URL",
                "postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db",
            ),
        )
    )
    redis_url: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_REDIS_URL",
            "redis://lcoh-redis:6379/0",
        )
    )
    secret_key: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_SECRET_KEY",
            "change-me-in-production",
        )
    )
    artifacts_path: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_ARTIFACTS_PATH",
            "/data/artifacts",
        )
    )
    engine_base_path: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_ENGINE_BASE_PATH",
            "/app/engine",
        )
    )
    engine_data_path: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_ENGINE_DATA_PATH",
            "",
        )
    )
    debug: bool = field(
        default_factory=lambda: os.environ.get(
            "LCOH_DEBUG",
            "false",
        ).lower() in ("true", "1", "yes")
    )
    session_max_age: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_SESSION_MAX_AGE", "86400")
        )
    )
    gateway_base_url: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_GATEWAY_BASE_URL",
            "http://mock-web:8000",
        )
    )
    gateway_webhook_secret: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_GATEWAY_WEBHOOK_SECRET",
            "whsec_dev_secret_here",
        )
    )
    webhook_base_url: str = field(
        # Internal URL where the gateway POSTs webhooks back to this app.
        # Must be reachable from the mock_payments container.
        default_factory=lambda: os.environ.get(
            "LCOH_WEBHOOK_BASE_URL",
            "http://a_lcoh-lcoh-web-1:8000",
        )
    )
    app_base_url: str = field(
        # External URL shown to users in success/cancel redirects.
        # Must be browser-reachable.
        default_factory=lambda: os.environ.get(
            "LCOH_APP_BASE_URL",
            "http://localhost:6010",
        )
    )
    smtp_host: str = field(
        default_factory=lambda: os.environ.get("LCOH_SMTP_HOST", "localhost")
    )
    smtp_port: int = field(
        default_factory=lambda: int(os.environ.get("LCOH_SMTP_PORT", "1025"))
    )
    smtp_user: str = field(
        default_factory=lambda: os.environ.get("LCOH_SMTP_USER", "")
    )
    smtp_password: str = field(
        default_factory=lambda: os.environ.get("LCOH_SMTP_PASSWORD", "")
    )
    smtp_use_tls: bool = field(
        default_factory=lambda: os.environ.get(
            "LCOH_SMTP_USE_TLS", "false"
        ).lower() in ("true", "1", "yes")
    )
    smtp_start_tls: bool = field(
        default_factory=lambda: os.environ.get(
            "LCOH_SMTP_START_TLS", "false"
        ).lower() in ("true", "1", "yes")
    )
    email_from: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_EMAIL_FROM", "noreply@calicat.io"
        )
    )
    stripe_secret_key: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_SECRET_KEY", "")
    )
    stripe_webhook_secret: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_WEBHOOK_SECRET", "")
    )
    stripe_publishable_key: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_PUBLISHABLE_KEY", "")
    )
    worker_concurrency: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_WORKER_CONCURRENCY", "8")
        )
    )
    avg_case_seconds: float = field(
        default_factory=lambda: float(
            os.environ.get("LCOH_AVG_CASE_SECONDS", "13.0")
        )
    )
    max_cases_per_scenario: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MAX_CASES_PER_SCENARIO", "1000")
        )
    )
    max_cases_per_session: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MAX_CASES_PER_SESSION", "3000")
        )
    )
    warn_cases_threshold: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_WARN_CASES_THRESHOLD", "500")
        )
    )
    opt_timeout_created_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_CREATED", "120")
        )
    )
    opt_timeout_validating_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_VALIDATING", "30")
        )
    )
    opt_timeout_meshing_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_MESHING", "60")
        )
    )
    opt_timeout_executing_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_EXECUTING", "900")
        )
    )
    opt_executing_idle_timeout_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_EXECUTING_IDLE_TIMEOUT", "300")
        )
    )
    opt_timeout_selecting_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_SELECTING", "30")
        )
    )
    opt_timeout_promoting_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_PROMOTING", "60")
        )
    )
    opt_timeout_dispatching_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_DISPATCHING", "120")
        )
    )
    opt_timeout_orchestrating_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_ORCHESTRATING", "1800")
        )
    )
    opt_timeout_finalizing_s: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_OPT_TIMEOUT_FINALIZING", "120")
        )
    )
    mesh_pressure_points_default: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MESH_PRESSURE_DEFAULT", "5")
        )
    )
    mesh_geometry_points_default: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MESH_GEOMETRY_DEFAULT", "7")
        )
    )
    mesh_membrane_candidates_default: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MESH_MEMBRANE_DEFAULT", "4")
        )
    )


def get_settings() -> Settings:
    """Return a Settings instance populated from the environment.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return Settings()
