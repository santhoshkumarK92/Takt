"""Runtime configuration (reads backend/.env)."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:  # pragma: no cover
    pass


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "")
    jwt_secret: str = os.getenv("JWT_SECRET", "kernel-demo-secret-change-me")
    demo_password: str = os.getenv("DEMO_PASSWORD", "")
    cors_origins: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    cache_ttl: int = int(os.getenv("CACHE_TTL_SECONDS", "300"))
    aoai_endpoint: str = os.getenv("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    aoai_key: str = os.getenv("AZURE_OPENAI_API_KEY", "")
    aoai_deployment: str = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1")
    aoai_version: str = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
    schema: str = "kernel"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.aoai_endpoint and self.aoai_key and "YOUR-RESOURCE" not in self.aoai_endpoint)


settings = Settings()
