"""Configuration management using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and Docker secrets."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- General ----
    app_env: str = Field(default="dev", alias="APP_ENV")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    app_base_url: str = Field(default="http://localhost:8000", alias="APP_BASE_URL")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    engine_version: str = Field(default="0.1.0", alias="ENGINE_VERSION")
    rubric_version: str = Field(default="0.1.0", alias="RUBRIC_VERSION")
    scoring_version: str = Field(default="0.1.0", alias="SCORING_VERSION")
    gate_threshold: int | None = Field(default=None, alias="GATE_THRESHOLD")
    gate_mode: str = Field(default="LOWER_BOUND", alias="GATE_MODE")
    auto_enable_repos: bool = Field(default=False, alias="AUTO_ENABLE_REPOS")

    @property
    def environment(self) -> str:
        """Return the environment name (alias for app_env)."""
        return self.app_env

    # ---- Database ----
    db_host: str = Field(default="localhost", alias="DB_HOST")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_name: str = Field(default="codetrust", alias="DB_NAME")
    db_app_user: str = Field(default="codetrust_app", alias="DB_APP_USER")
    db_migrator_user: str = Field(default="codetrust_migrator", alias="DB_MIGRATOR_USER")

    # Passwords loaded from Docker secrets files
    db_app_password: SecretStr | None = Field(default=None, alias="DB_APP_PASSWORD")
    db_migrator_password: SecretStr | None = Field(default=None, alias="DB_MIGRATOR_PASSWORD")
    db_owner_password: SecretStr | None = Field(default=None, alias="DB_OWNER_PASSWORD")

    @property
    def database_url(self) -> str:
        """Construct database URL for the app user."""
        pw = self.db_app_password.get_secret_value() if self.db_app_password else ""
        return f"postgresql+psycopg://{self.db_app_user}:{pw}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def migrator_database_url(self) -> str:
        """Construct database URL for the migrator user."""
        pw = self.db_migrator_password.get_secret_value() if self.db_migrator_password else ""
        return (
            f"postgresql+psycopg://{self.db_migrator_user}:{pw}@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    # ---- GitHub App ----
    github_app_id: int = Field(default=0, alias="GITHUB_APP_ID")
    github_app_slug: str = Field(default="codetrust-dev", alias="GITHUB_APP_SLUG")
    github_oauth_client_id: str = Field(default="", alias="GITHUB_OAUTH_CLIENT_ID")
    github_app_private_key: SecretStr | None = Field(default=None, alias="GITHUB_APP_PRIVATE_KEY")
    github_webhook_secret: SecretStr | None = Field(default=None, alias="GITHUB_WEBHOOK_SECRET")
    github_oauth_client_secret: SecretStr | None = Field(default=None, alias="GITHUB_OAUTH_CLIENT_SECRET")

    # ---- LLM ----
    llm_provider: str = Field(default="anthropic", alias="LLM_PROVIDER")  # anthropic|openai|openai_compatible
    llm_base_url: str | None = Field(default=None, alias="LLM_BASE_URL")
    llm_model_triage: str = Field(default="claude-haiku-5-5", alias="LLM_MODEL_TRIAGE")
    llm_model_generate: str = Field(default="claude-sonnet-5-5", alias="LLM_MODEL_GENERATE")
    llm_call_timeout_s: int = Field(default=45, alias="LLM_CALL_TIMEOUT_S")
    llm_max_repair_retries: int = Field(default=2, alias="LLM_MAX_REPAIR_RETRIES")
    run_max_cost_usd: float = Field(default=0.75, alias="RUN_MAX_COST_USD")
    run_max_tokens: int = Field(default=400000, alias="RUN_MAX_TOKENS")
    llm_api_key: SecretStr | None = Field(default=None, alias="LLM_API_KEY")

    # ---- Sandbox ----
    container_bin: str = Field(default="podman", alias="CONTAINER_BIN")
    sandbox_docker_host: str = Field(
        default="unix:///run/user/1000/podman/podman.sock", alias="SANDBOX_DOCKER_HOST"
    )
    sandbox_image: str = Field(default="codetrust-sandbox@sha256:REPLACE_AFTER_BUILD", alias="SANDBOX_IMAGE")
    sandbox_runtime: str = Field(default="runc", alias="SANDBOX_RUNTIME")
    sandbox_seccomp_profile: str = Field(
        default="/etc/codetrust/seccomp-sandbox.json", alias="SANDBOX_SECCOMP_PROFILE"
    )
    sandbox_cpus: float = Field(default=1.5, alias="SANDBOX_CPUS")
    sandbox_memory_mb: int = Field(default=1024, alias="SANDBOX_MEMORY_MB")
    sandbox_pids: int = Field(default=256, alias="SANDBOX_PIDS")
    workspace_root: str = Field(default="/var/lib/codetrust/ws", alias="WORKSPACE_ROOT")
    wheelhouse_root: str = Field(default="/var/lib/codetrust/wheels", alias="WHEELHOUSE_ROOT")
    max_clone_bytes: int = Field(default=209715200, alias="MAX_CLONE_BYTES")
    max_workspace_files: int = Field(default=20000, alias="MAX_WORKSPACE_FILES")
    worker_id: str = Field(default="worker-1", alias="WORKER_ID")
    worker_poll_interval_s: int = Field(default=2, alias="WORKER_POLL_INTERVAL_S")
    worker_concurrency: int = Field(default=1, alias="WORKER_CONCURRENCY")
    run_deadline_min: int = Field(default=20, alias="RUN_DEADLINE_MIN")

    # ---- Egress ----
    https_proxy: str = Field(default="http://egress-proxy:8888", alias="HTTPS_PROXY")
    no_proxy: str = Field(default="postgres,localhost", alias="NO_PROXY")

    # ---- Sessions / Privacy ----
    session_idle_hours: int = Field(default=8, alias="SESSION_IDLE_HOURS")
    session_absolute_days: int = Field(default=7, alias="SESSION_ABSOLUTE_DAYS")
    retention_default_days: int = Field(default=90, alias="RETENTION_DEFAULT_DAYS")

    # ---- Secrets (loaded from files) ----
    session_signing_key: SecretStr | None = Field(default=None, alias="SESSION_SIGNING_KEY")
    field_encryption_keys: SecretStr | None = Field(default=None, alias="FIELD_ENCRYPTION_KEYS")

    def load_secrets_from_files(self, secrets_dir: Path | None = None) -> None:
        """Load secret values from Docker secrets files or local secrets directory."""
        # Default to Docker secrets path, but also check local ./secrets for host dev
        search_dirs = []
        if secrets_dir:
            search_dirs.append(secrets_dir)
        else:
            search_dirs.append(Path("/run/secrets"))  # Docker secrets
            search_dirs.append(Path.cwd() / "secrets")  # Local dev secrets

        secret_mapping = {
            "db_app_password": "db_app_password",
            "db_migrator_password": "db_migrator_password",
            "db_owner_password": "db_owner_password",
            "github_app_private_key": "github_app_private_key",
            "github_webhook_secret": "github_webhook_secret",
            "github_oauth_client_secret": "github_oauth_client_secret",
            "llm_api_key": "llm_api_key",
            "session_signing_key": "session_signing_key",
            "field_encryption_keys": "field_encryption_keys",
        }

        for attr, filename in secret_mapping.items():
            if getattr(self, attr):
                continue
            for search_dir in search_dirs:
                secret_path = search_dir / filename
                if secret_path.exists():
                    value = secret_path.read_text().strip()
                    setattr(self, attr, SecretStr(value))
                    break

    def get_webhook_secret_bytes(self) -> bytes:
        """Get webhook secret as bytes for HMAC verification."""
        if self.github_webhook_secret:
            return self.github_webhook_secret.get_secret_value().encode()
        return b""


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    settings = Settings()
    settings.load_secrets_from_files()
    return settings
