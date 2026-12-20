from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / '.env', env_file_encoding='utf-8',
        extra='ignore', hide_input_in_errors=True,
    )
    app_environment: Literal['development', 'test'] = 'development'
    api_host: str = '127.0.0.1'
    api_port: int = Field(default=8000, ge=1024, le=65535)
    web_port: int = Field(default=5173, ge=1024, le=65535)
    database_url: SecretStr | None = None
    database_timeout: float = Field(default=3.0, ge=0.1, le=15)
    teacher_invite_code: SecretStr | None = None
    llm_api_key: SecretStr | None = None
    llm_base_url: str = 'https://api.deepseek.com'
    llm_model: str = 'deepseek-flash'
    llm_timeout_seconds: float = Field(default=40, ge=1, le=120)
    llm_max_retries: int = Field(default=0, ge=0, le=2)
    llm_trust_env: bool = False
    assistant_api_base_url: str | None = None
    assistant_api_key: SecretStr | None = None
    assistant_model: str = ''
    event_cursor_ttl_seconds: int = Field(default=86400, ge=1, le=604800)
    event_poll_seconds: float = Field(default=0.25, ge=0.02, le=5)
    event_heartbeat_seconds: float = Field(default=10, ge=0.1, le=60)

    @field_validator('database_url', 'llm_api_key', 'assistant_api_base_url', 'assistant_api_key', mode='before')
    @classmethod
    def blank_url(cls, value):
        return None if value == '' else value

    @field_validator('database_url')
    @classmethod
    def postgres_only(cls, value):
        if value and not value.get_secret_value().startswith('postgresql+psycopg://'):
            raise ValueError('DATABASE_URL must use postgresql+psycopg://')
        return value

    @property
    def allowed_origins(self):
        return [f'http://127.0.0.1:{self.web_port}', f'http://localhost:{self.web_port}']
