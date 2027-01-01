"""Server-side settings. Nothing here is exposed to the UI."""
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    access_password: str = ""
    session_secret: str = ""
    public_origin: str = "http://localhost:8000"
    production: bool = False
    nvidia_api_key: str
    chat_url: str = "https://integrate.api.nvidia.com/v1"
    rerank_base: str = "https://ai.api.nvidia.com/v1/retrieval"
    chat_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    vision_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    fallback_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    embed_model: str = "nvidia/nemotron-3.5-embed-1b"
    rerank_model: str = "nvidia/nemotron-3.5-rerank-8b"
    temperature: float = 0.5
    max_tokens: int = 4096
    # Optional separate model; blank uses the configured primary chat model.
    analysis_model: str = ""
    tone_analysis_enabled: bool = True
    analysis_max_tokens: int = 4096
    # memory and retrieval
    recent_messages: int = 12
    summarize_after_chars: int = 24000
    retrieve_k: int = 20
    rerank_k: int = 5
    # limits
    max_images: int = 4
    max_image_mb: int = 8
    max_text_chars: int = 8000
    # Transport uses small chunks; total file cap is configurable for disk safety.
    max_import_mb: int = 512
    requests_per_minute: int = 15
    cookie_secure: bool = False

    db_path: Path = ROOT / "data" / "app.db"
    knowledge_dir: Path = ROOT / "knowledge"
    instructions_file: Path = ROOT / "config" / "instructions.md"

@lru_cache
def get_settings() -> Settings:
    return Settings()
