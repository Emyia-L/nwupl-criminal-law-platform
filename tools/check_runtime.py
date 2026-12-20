"""Read-only integration check against running local services, with a safe report."""
import importlib.metadata
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
import httpx
from apps.api.app.settings import ROOT, Settings


def run():
    settings = Settings()
    base = f'http://127.0.0.1:{settings.api_port}'
    web = f'http://127.0.0.1:{settings.web_port}'
    with httpx.Client(timeout=10, trust_env=False) as client:
        live = client.get(base + '/api/v1/health/live')
        ready = client.get(base + '/api/v1/health/ready')
        system = client.get(web + '/api/v1/system')
        front = client.get(web)
        routes = client.get(base + '/openapi.json')
    checks = {
        'liveness': live.status_code == 200,
        'postgresql_connection': ready.status_code == 200 and ready.json()['status'] == 'ok',
        'frontend_http': front.status_code == 200,
        'vite_proxy': system.status_code == 200 and len(system.json()['modules']) == 4,
        'runtime_schema_only_lists_implemented_routes': set(routes.json()['paths']) == {
            '/api/v1/health/live', '/api/v1/health/ready', '/api/v1/system',
            '/api/v1/dev/interaction-sessions', '/api/v1/dev/interaction-sessions/{session_id}',
            '/api/v1/dev/interaction-sessions/{session_id}/inputs',
            '/api/v1/dev/interaction-sessions/{session_id}/control',
            '/api/v1/dev/interaction-sessions/{session_id}/events',
            '/api/v1/trial-packages','/api/v1/review-sessions','/api/v1/trials/{id}/review','/api/v1/trials/{id}/evaluate','/api/v1/trials/{id}/forks','/api/v1/evaluations/{id}','/api/v1/evaluations/{id}/corrections',
            '/api/v1/exports','/api/v1/exports/{id}','/api/v1/exports/{id}/download','/api/v1/admin/content/{id}','/api/v1/admin/content/{id}/publish','/api/v1/admin/course-editions','/api/v1/court-packages','/api/v1/trials','/api/v1/trials/{id}','/api/v1/trials/{id}/commands','/api/v1/trials/{id}/control','/api/v1/trials/{id}/actions','/api/v1/trials/{id}/events',
            '/api/v1/analyses', '/api/v1/analysis-cases', '/api/v1/analyses/{session_id}',
            '/api/v1/analyses/{session_id}/events','/api/v1/analyses/{session_id}/control',
            '/api/v1/analyses/{session_id}/inputs','/api/v1/analyses/{session_id}/revisions',
            '/api/v1/catalog', '/api/v1/crimes/{crime_id}', '/api/v1/comparisons', '/api/v1/study',
            '/api/v1/study/{session_id}', '/api/v1/study/{session_id}/steps', '/api/v1/exercises/attempts',
            '/api/v1/learning', '/api/v1/study-editions/{version}/review', '/api/v1/study-editions/{version}/release',
            '/api/v1/sources', '/api/v1/sources/search', '/api/v1/sources/check-citation', '/api/v1/sources/passages',
            '/api/v1/sources/{source_id}/versions/{version}', '/api/v1/uploads',
            '/api/v1/uploads/{upload_id}', '/api/v1/uploads/{upload_id}/original',
            '/api/v1/account/recovery-code', '/api/v1/account/reset-password', '/api/v1/account/login', '/api/v1/account/register', '/api/v1/account/logout', '/api/v1/classes',
            '/api/v1/classes/join', '/api/v1/classes/{cid}', '/api/v1/classes/{cid}/tasks',
            '/api/v1/classes/{cid}/tasks/{tid}/submit', '/api/v1/classes/{cid}/tasks/{tid}/review/{student}', '/api/v1/identity', '/api/v1/cases',
            '/api/v1/cases/{case_id}/versions/{version}', '/api/v1/trial-packages/{package_id}/versions/{version}',
            '/api/v1/admin/content', '/api/v1/admin/content/{content_id}',
            '/api/v1/trials/{session_id}/materials', '/api/v1/trials/{session_id}/materials/{material_id}'},
    }
    report = {
        'checked_at': datetime.now(timezone.utc).isoformat(), 'python': platform.python_version(),
        'phase': system.json()['phase'],
        'versions': {name: importlib.metadata.version(name) for name in ['fastapi', 'uvicorn', 'sqlalchemy', 'psycopg']},
        'checks': checks, 'database': ready.json(), 'status': 'passed' if all(checks.values()) else 'failed',
        'scope': 'Running web/API connectivity; includes M2 through M7 routes.',
        'docker_compose_executed': False,
    }
    path = ROOT / 'docs/validation/runtime-current.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report['status'] == 'passed'


if __name__ == '__main__':
    raise SystemExit(0 if run() else 1)
