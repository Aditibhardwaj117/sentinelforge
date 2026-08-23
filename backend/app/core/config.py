from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "SentinelForge"
    database_url: str = "sqlite:///./sentinelforge.db"
    workspace_root: str = "./data/workspaces"
    upload_root: str = "./data/uploads"
    max_upload_bytes: int = 10 * 1024 * 1024
    sandbox_timeout_seconds: int = 10
    max_output_bytes: int = 64 * 1024
    max_files: int = 200
    cors_origins: str = "http://localhost:5173"
    model_mode: str = "local-tfidf"
    external_processing: bool = False
    rate_limit_per_minute: int = 60
    ollama_enabled: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:0.5b"
    model_timeout_seconds: int = 20
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
