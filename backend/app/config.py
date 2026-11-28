from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    google_maps_api_key: str = ""
    lmstudio_base_url: str = "http://host.docker.internal:1234/v1"
    embedding_model: str = ""
    chat_model: str = ""
    timeline_path: str = "/data/timeline.json"
    db_path: str = "/data/itudoko.duckdb"


@lru_cache
def get_settings() -> Settings:
    return Settings()
