"""Validate once, create both framework clients from the same immutable config."""
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from ..settings import Settings


class RuntimeFailure(RuntimeError):
    def __init__(self, code: str, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class ModelConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra='forbid', hide_input_in_errors=True)
    api_key: SecretStr = Field(repr=False)
    base_url: str
    model: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}$')
    timeout_seconds: float = Field(default=40, ge=1, le=120)
    max_retries: int = Field(default=0, ge=0, le=2)
    trust_env: bool = False

    @field_validator('api_key')
    @classmethod
    def nonempty_key(cls, value):
        if not value.get_secret_value().strip():
            raise ValueError('empty credential')
        return value

    @field_validator('base_url')
    @classmethod
    def normalize_url(cls, value):
        parts = urlsplit(value.strip())
        if parts.scheme not in {'https', 'http'} or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError('invalid model endpoint')
        if parts.scheme == 'http' and parts.hostname not in {'127.0.0.1', 'localhost', '::1'}:
            raise ValueError('HTTPS required outside localhost')
        path = parts.path.rstrip('/') or '/v1'
        return urlunsplit((parts.scheme, parts.netloc, path, '', ''))

    @classmethod
    def from_settings(cls, settings: Settings):
        if not settings.llm_api_key:
            raise RuntimeFailure('MODEL_NOT_CONFIGURED')
        try:
            return cls(api_key=settings.llm_api_key, base_url=settings.llm_base_url,
                model=settings.llm_model, timeout_seconds=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries, trust_env=settings.llm_trust_env)
        except ValueError:
            raise RuntimeFailure('MODEL_CONFIG_INVALID') from None
