from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _is_public_https(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.hostname) and parts.hostname not in LOCAL_HOSTS


class Settings(BaseSettings):
    app_name: str = "My World API"
    environment: str = "development"

    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)
    ip_hash_secret: SecretStr = Field(min_length=32)

    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = True
    cors_origins: list[str] = ["http://localhost:3000"]
    trusted_proxy_hops: int = Field(default=0, ge=0, le=3)

    tmdb_api_token: SecretStr | None = None
    igdb_client_id: str | None = None
    igdb_client_secret: SecretStr | None = None
    catalogue_user_agent: str = "MyWorld/0.1 (+https://github.com/liviakiss/my-world)"

    frontend_url: str = "http://localhost:3000"
    email_provider: Literal["console", "resend"] = "console"
    email_from: str = "My World <onboarding@resend.dev>"
    resend_api_key: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def require_real_email(self) -> "Settings":
        if self.email_provider == "resend" and self.resend_api_key is None:
            raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend")
        return self

    @model_validator(mode="after")
    def require_safe_production_settings(self) -> "Settings":
        if not self.is_production:
            return self
        problems = []
        if self.email_provider != "resend":
            problems.append("EMAIL_PROVIDER must be resend")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        if self.trusted_proxy_hops == 0:
            problems.append("TRUSTED_PROXY_HOPS must be at least 1 behind the hosting proxy")
        if not _is_public_https(self.frontend_url):
            problems.append("FRONTEND_URL must be a public https:// address")
        if not self.cors_origins or not all(_is_public_https(o) for o in self.cors_origins):
            problems.append("CORS_ORIGINS must only contain public https:// addresses")
        if problems:
            raise ValueError("unsafe production settings: " + "; ".join(problems))
        return self


settings = Settings()
