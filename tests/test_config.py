import pytest

from src.config import DatabaseConfig, ETLConfig


def test_database_config_reads_required_values(monkeypatch):
    monkeypatch.setenv("DB_HOST", "db.example.invalid")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "analytics")
    monkeypatch.setenv("DB_USER", "etl")
    monkeypatch.setenv("DB_PASSWORD", "test-only-password")
    monkeypatch.setenv("DB_SSLMODE", "require")

    config = DatabaseConfig.from_env()

    assert config.host == "db.example.invalid"
    assert config.port == 5432
    assert config.name == "analytics"
    assert config.user == "etl"
    assert config.password == "test-only-password"
    assert config.sslmode == "require"


def test_database_config_reports_missing_settings(monkeypatch):
    monkeypatch.setattr("src.config.load_dotenv", lambda *_args, **_kwargs: None)
    for key in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(ValueError, match="DB_HOST"):
        DatabaseConfig.from_env()


def test_database_config_rejects_non_numeric_port(monkeypatch):
    monkeypatch.setenv("DB_HOST", "db.example.invalid")
    monkeypatch.setenv("DB_PORT", "invalid")
    monkeypatch.setenv("DB_NAME", "analytics")
    monkeypatch.setenv("DB_USER", "etl")
    monkeypatch.setenv("DB_PASSWORD", "test-only-password")

    with pytest.raises(ValueError, match="DB_PORT must be an integer"):
        DatabaseConfig.from_env()


def test_etl_config_resolves_relative_sqlite_path_from_repo_root(monkeypatch):
    monkeypatch.setattr("src.config.load_dotenv", lambda *_args, **_kwargs: None)
    monkeypatch.setenv("SQLITE_SOURCE_PATH", "../RoddysCoffee-Windows-v5/roddy_cafe.db")

    config = ETLConfig.from_env()

    assert config.sqlite_source_path.name == "roddy_cafe.db"
    assert config.sqlite_source_path.is_absolute()
