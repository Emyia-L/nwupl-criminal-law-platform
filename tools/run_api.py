"""Run from workspace root: uv run python -m tools.run_api."""
import asyncio
import uvicorn
from apps.api.app.settings import Settings

def database_loop():
    # psycopg async requires a selector event loop on Windows. Uvicorn's
    # current default there is ProactorEventLoop, so choose explicitly.
    return asyncio.SelectorEventLoop()


if __name__ == '__main__':
    settings = Settings()
    uvicorn.run('apps.api.app.main:app', host=settings.api_host, port=settings.api_port,
        loop='tools.run_api:database_loop', log_level='info', access_log=True)
