"""Create development configuration without printing secrets or replacing existing values."""
from pathlib import Path
import re
import secrets
from urllib.parse import quote
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def bootstrap():
    path = ROOT / '.env'
    text = path.read_text(encoding='utf-8') if path.exists() else (ROOT / '.env.example').read_text(encoding='utf-8')
    current = dict(dotenv_values(stream=__import__('io').StringIO(text)))
    defaults = {
        'APP_ENVIRONMENT': 'development', 'API_HOST': '127.0.0.1', 'API_PORT': '8000',
        'WEB_PORT': '5173', 'DB_MODE': 'local', 'POSTGRES_HOST': '127.0.0.1',
        'POSTGRES_PORT': '55432', 'POSTGRES_DB': 'criminal_demo', 'POSTGRES_USER': 'criminal_demo',
    }
    for key, value in defaults.items():
        if not current.get(key): current[key] = value
    if not current.get('POSTGRES_PASSWORD'):
        if (ROOT / 'var/postgres/PG_VERSION').exists():
            raise SystemExit('Existing database found; restore its POSTGRES_PASSWORD before setup. No data changed.')
        current['POSTGRES_PASSWORD'] = secrets.token_urlsafe(24)
    if not current.get('DATABASE_URL'):
        current['DATABASE_URL'] = (
            f"postgresql+psycopg://{quote(current['POSTGRES_USER'], safe='')}:"
            f"{quote(current['POSTGRES_PASSWORD'], safe='')}@{current['POSTGRES_HOST']}:"
            f"{current['POSTGRES_PORT']}/{quote(current['POSTGRES_DB'], safe='')}"
        )
    for key in [*defaults, 'POSTGRES_PASSWORD', 'DATABASE_URL']:
        # Only fill absent or blank entries. Keep all user-provided credentials untouched.
        pattern = re.compile(rf'^{re.escape(key)}\s*=.*$', re.M)
        existing = dotenv_values(stream=__import__('io').StringIO(text)).get(key)
        if not existing:
            line = f'{key}={current[key]}'
            text = pattern.sub(lambda _: line, text) if pattern.search(text) else text.rstrip() + '\n' + line + '\n'
    path.write_text(text, encoding='utf-8')
    print('Local .env ready. Database credential generated or preserved; values are not displayed.')


if __name__ == '__main__':
    bootstrap()
