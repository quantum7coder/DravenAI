from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    PROJECT_NAME: str = "LifeDesk AI Backend"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Database Configuration (supports both asyncpg for Postgres and aiosqlite for local tests)
    DATABASE_URL: str = "sqlite+aiosqlite:///./lifedesk.db"

    # Base paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    STORAGE_ROOT: Path = BASE_DIR / "storage"
    DOCUMENTS_STORAGE_DIR: Path = BASE_DIR / "storage" / "documents"

    # Constraints
    MAX_UPLOAD_SIZE_BYTES: int = 25 * 1024 * 1024  # 25MB
    ALLOWED_MIME_TYPES: list[str] = [
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/webp",
        "text/plain",
        "text/markdown",
        "application/json",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ]

    DEFAULT_SEARCH_TOP_K: int = 5
    DEFAULT_SEARCH_MODE: str = "hybrid"

    # Google OAuth Settings for Live Gmail Integration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://127.0.0.1:8000/api/v1/agent/mail/callback"


settings = Settings()
# Ensure directories exist
try:
    settings.DOCUMENTS_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    pass
