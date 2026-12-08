import pytest
from pydantic import ValidationError

from app.config import Settings

BASE = {
    "database_url": "postgresql+psycopg://u:p@h/db",
    "jwt_secret": "j" * 40,
    "ip_hash_secret": "i" * 40,
}


SAFE_PRODUCTION = {
    **BASE,
    "environment": "production",
    "email_provider": "resend",
    "resend_api_key": "re_test",
    "cookie_secure": True,
    "trusted_proxy_hops": 1,
    "frontend_url": "https://myworld.example",
    "cors_origins": ["https://myworld.example"],
}


def test_safe_production_settings_are_accepted():
    settings = Settings(_env_file=None, **SAFE_PRODUCTION)

    assert settings.is_production


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"email_provider": "console"}, "EMAIL_PROVIDER"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"trusted_proxy_hops": 0}, "TRUSTED_PROXY_HOPS"),
        ({"frontend_url": "http://myworld.example"}, "FRONTEND_URL"),
        ({"cors_origins": ["https://myworld.example", "http://localhost:3000"]}, "CORS_ORIGINS"),
        ({"cors_origins": ["https://localhost"]}, "CORS_ORIGINS"),
        ({"cors_origins": []}, "CORS_ORIGINS"),
    ],
)
def test_production_refuses_unsafe_settings(override, message):
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **{**SAFE_PRODUCTION, **override})


def test_development_defaults_are_still_allowed():
    settings = Settings(_env_file=None, **BASE)

    assert not settings.is_production


def test_resend_needs_an_api_key():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, email_provider="resend", **BASE)


def test_empty_optional_values_count_as_missing(monkeypatch):
    monkeypatch.setenv("TMDB_API_TOKEN", "")
    monkeypatch.setenv("IGDB_CLIENT_SECRET", "")

    settings = Settings(_env_file=None, **BASE)

    assert settings.tmdb_api_token is None
    assert settings.igdb_client_secret is None
