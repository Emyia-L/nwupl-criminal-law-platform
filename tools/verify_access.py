"""Read-only real HTTP checks of the current unreviewed demo content and identities."""
from datetime import datetime, timezone
import json
from uuid import uuid4

import httpx
from tools.verify_account import verification_headers
from apps.api.app.settings import ROOT, Settings


def verify():
    settings = Settings()
    checks = {}
    report = dict(task='T010', checked_at=datetime.now(timezone.utc).isoformat(), mode='real_http_read_only')
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{settings.api_port}/api/v1', timeout=10, trust_env=False) as client:
            student = verification_headers('student')
            teacher = verification_headers('teacher')
            choices = client.get('/dev/identities')
            checks['identity_directory_closed'] = choices.status_code == 404
            checks['anonymous_identity_denied_401'] = client.get('/identity').status_code == 401
            identity = client.get('/identity', headers={**student, 'X-Role': 'teacher', 'X-Evaluator': 'true'})
            checks['client_role_headers_do_not_elevate'] = identity.status_code == 200 and identity.json()['role'] == 'student'
            checks['internal_evaluator_not_a_demo_identity'] = client.get('/identity', headers={'X-Demo-User': 'evaluator'}).status_code == 401
            checks['student_teacher_catalog_denied_403'] = client.get('/admin/content', headers=student).status_code == 403
            checks['student_guide_denied_403'] = client.get('/admin/content/C001.guide', headers=student).status_code == 403
            checks['student_rubric_denied_403'] = client.get('/admin/content/RUBRIC.defender', headers=student).status_code == 403
            listing = client.get('/admin/content', headers=teacher)
            checks['teacher_can_preview_unpublished_content'] = listing.status_code == 200 and any(
                v['ref']['id'] == 'C001.guide' and v['status'] == 'pending_review' for v in listing.json()['items'])
            checks['teacher_list_excludes_role_cards'] = listing.status_code == 200 and all(v['kind'] != 'role_card' for v in listing.json()['items'])
            checks['teacher_guide_preview'] = client.get('/admin/content/C001.guide?kind=teacher_guide&version=1', headers=teacher).status_code == 200
            checks['teacher_has_no_default_role_note_access'] = client.get('/admin/content/C001.prosecutor?kind=role_card', headers=teacher).status_code == 404
            cases = client.get('/cases', headers=student)
            checks['pending_cases_not_listed_as_published'] = cases.status_code == 200 and cases.json()['items'] == []
            checks['pending_case_direct_read_denied'] = client.get('/cases/C001/versions/1', headers=student).status_code == 404
            checks['pending_package_direct_read_denied'] = client.get('/trial-packages/C001.trial/versions/1', headers=student).status_code == 404
            checks['unknown_training_hidden_404'] = client.get(f'/trials/{uuid4()}/materials', headers=student).status_code == 404
            checks['private_responses_not_cached'] = listing.headers.get('Cache-Control') == 'no-store' and 'Cookie' in listing.headers.get('Vary', '')
        report.update(status='passed' if all(checks.values()) else 'failed', checks=checks,
            scope='Current unpublished seed remains unpublished; frozen-seat material boundaries are separately tested in isolated PostgreSQL schemas.')
    except Exception as exc:
        report.update(status='failed', error_type=type(exc).__name__, checks=checks)
    target = ROOT/'docs/validation/T010-http.json'
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report['status'] == 'passed'


if __name__ == '__main__':
    raise SystemExit(0 if verify() else 1)
