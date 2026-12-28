from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", extra="ignore")

    database_url: str
    jwt_secret: str
    environment: str = "development"
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # "auto" uses Gemini when a key is present and the local extractive engine otherwise.
    ai_mode: str = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"

    embedding_model: str = "intfloat/multilingual-e5-small"
    model_cache: str = str(BACKEND / ".models")
    storage_dir: str = str(ROOT / ".data" / "storage")
    chroma_dir: str = str(ROOT / ".data" / "chroma")
    corpus_dir: str = str(ROOT / "corpus")
    max_upload_mb: int = 40
    ocr_languages: str = "eng"
    cors_origins: str = "http://localhost:5173"
    demo_password: str = ""


settings = Settings()
if len(settings.jwt_secret) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")
