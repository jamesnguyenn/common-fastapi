from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Chatbot App"
    database_url: str  # required (DATABASE_URL); the app fails fast at startup when missing
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)
    db_echo: bool = False
    env: Literal["dev", "prod"] = "dev"
    # Optional override; when unset: dev -> INFO, prod -> WARNING.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("env", mode="before")
    @classmethod
    def _lower_env(cls, v):
        return v.lower() if isinstance(v, str) else v

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_level(cls, v):
        if v == "":
            return None
        return v.upper() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _default_log_level(self):
        if self.log_level is None:
            self.log_level = "WARNING" if self.env == "prod" else "INFO"
        return self


@lru_cache
def get_settings():
    return Settings()
