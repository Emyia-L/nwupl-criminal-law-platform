"""Connection lifecycle and caller-owned business transactions; migrations stay explicit."""
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from .settings import Settings

log = logging.getLogger(__name__)


class DatabaseStatus(BaseModel):
    status: Literal['ok', 'unavailable', 'not_configured']
    server_version: str | None = None
    vector_available: bool = False
    vector_installed: bool = False


class Database:
    def __init__(self, settings: Settings):
        self.timeout = settings.database_timeout
        self.engine = None
        self.sessions = None
        if settings.database_url:
            self.engine = create_async_engine(
                settings.database_url.get_secret_value(),
                pool_pre_ping=True, echo=False, hide_parameters=True,
                connect_args={'connect_timeout': max(1, int(self.timeout))},
            )
            self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self):
        if self.sessions is None:
            raise RuntimeError('DATABASE_NOT_CONFIGURED')
        async with self.sessions.begin() as session:
            yield session

    async def health(self) -> DatabaseStatus:
        if self.engine is None:
            return DatabaseStatus(status='not_configured')
        try:
            async with asyncio.timeout(self.timeout):
                async with self.engine.connect() as conn:
                    version = await conn.scalar(text('SHOW server_version'))
                    available = await conn.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector')"))
                    installed = await conn.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"))
                    return DatabaseStatus(status='ok', server_version=version,
                        vector_available=bool(available), vector_installed=bool(installed))
        except Exception as exc:
            # Never print a connection URL or database password in responses/logs.
            log.warning('Database probe unavailable: %s', type(exc).__name__)
            return DatabaseStatus(status='unavailable')

    async def close(self):
        if self.engine is not None:
            await self.engine.dispose()
