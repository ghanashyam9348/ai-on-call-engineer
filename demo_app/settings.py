from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables of the same name."""

    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str = "postgresql://postgres@127.0.0.1:5432/postgres"
    inventory_url: str = "http://127.0.0.1:8002"
    payments_url: str = "http://127.0.0.1:8003"
    telemetry_dir: str = "var/telemetry"
    faults_enabled: bool = False

    db_pool_size: int = 10
    db_pool_timeout_s: float = 2.0
    db_lock_timeout_ms: int = 1500
    upstream_timeout_s: float = 2.0
    memory_limit_mb: int = 300
    metric_interval_s: float = 5.0
