import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = REPOSITORY_ROOT / ".env"


def load_environment() -> None:
    load_dotenv(ENV_PATH)


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    name: str
    user: str
    password: str
    sslmode: str = "require"

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        load_environment()
        values = {
            "DB_HOST": os.getenv("DB_HOST"),
            "DB_PORT": os.getenv("DB_PORT", "5432"),
            "DB_NAME": os.getenv("DB_NAME"),
            "DB_USER": os.getenv("DB_USER"),
            "DB_PASSWORD": os.getenv("DB_PASSWORD"),
        }
        missing = [key for key, value in values.items() if not value]
        if missing:
            raise ValueError("Missing PostgreSQL settings: " + ", ".join(missing))

        try:
            port = int(values["DB_PORT"])
        except ValueError as error:
            raise ValueError("DB_PORT must be an integer") from error

        return cls(
            host=values["DB_HOST"],
            port=port,
            name=values["DB_NAME"],
            user=values["DB_USER"],
            password=values["DB_PASSWORD"],
            sslmode=os.getenv("DB_SSLMODE", "require"),
        )


@dataclass(frozen=True)
class ETLConfig:
    sqlite_source_path: Path

    @classmethod
    def from_env(cls) -> "ETLConfig":
        load_environment()
        configured_path = os.getenv(
            "SQLITE_SOURCE_PATH",
            "../RoddysCoffee-Windows-v5/roddy_cafe.db",
        )
        path = Path(configured_path).expanduser()
        if not path.is_absolute():
            path = REPOSITORY_ROOT / path
        return cls(sqlite_source_path=path.resolve())
