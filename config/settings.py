from pydantic_settings import BaseSettings
from pydantic import field_validator


class Settings(BaseSettings):
    META_APP_ID: str
    META_APP_SECRET: str
    META_ACCESS_TOKEN: str
    META_AD_ACCOUNT_ID: str  # Format: "act_XXXXXXXXXX"
    META_API_VERSION: str = "v21.0"
    META_PAGE_ID: str = ""  # Default-Page, kann in YAML überschrieben werden

    DATABASE_URL: str = "sqlite:///./meta_ads.db"
    LOG_LEVEL: str = "INFO"

    WEB_HOST: str = "127.0.0.1"
    WEB_PORT: int = 8000

    @field_validator("META_AD_ACCOUNT_ID")
    @classmethod
    def validate_account_id(cls, v: str) -> str:
        if not v.startswith("act_"):
            raise ValueError("META_AD_ACCOUNT_ID muss mit 'act_' beginnen (z.B. act_123456789)")
        return v

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
