"""Settings, read from environment variables. See .env.example."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND.parent / ".env")


def _database_url() -> str:
    url = os.getenv("DATABASE_URL") or f"sqlite:///{(BACKEND / 'twiggy.db').as_posix()}"
    # Hosts hand out postgres:// URLs. SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str = _database_url()
    static_dir: Path = BACKEND.parent / "frontend" / "dist"
    secure_cookies: bool = os.getenv("SECURE_COOKIES", "false").lower() == "true"

    # False when the database is on a disk that is wiped at every restart, as on the free host.
    accounts_last: bool = not _database_url().startswith("sqlite:////tmp/")

    # Above this many rupees an order needs a second yes.
    second_confirmation_above: int = 2000
    confirmation_minutes: int = 10
    session_days: int = 30

    # How many simulated minutes pass in one real minute. At 6, a 30 minute delivery takes 5.
    simulator_speed: float = float(os.getenv("SIMULATOR_SPEED", "6"))

    # "auto" uses a language model when a key is set. "rules" never does.
    genie_brain: str = os.getenv("GENIE_BRAIN", "auto")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_models: tuple[str, ...] = tuple(os.getenv("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(","))
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_models: tuple[str, ...] = tuple(os.getenv("GEMINI_MODELS", "gemini-helium").split(","))
    llm_timeout_seconds: float = 12.0


settings = Settings()
