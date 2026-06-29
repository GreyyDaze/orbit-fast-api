from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    debug: bool = True
    secret_key: str = "change-me-in-production"
    database_url: str = "postgresql+asyncpg://postgres:dev_password_123@localhost:5433/feedback_board"
    redis_url: str = "redis://localhost:6379/0"
    allowed_hosts: str = "localhost,127.0.0.1"
    cors_allowed_origins: str = "http://localhost:3000"

    stripe_public_key: str = ""
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    frontend_url: str = "http://localhost:3000"

    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440

    api_v1_prefix: str = "/api/v1"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def cors_allowed_origins_list(self) -> list[str]:
        return [h.strip() for h in self.cors_allowed_origins.split(",") if h.strip()]

    @property
    def database_url_async(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and "+asyncpg" not in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
