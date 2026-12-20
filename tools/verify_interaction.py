"""Verify real HTTP/SSE persistence and replay without any model request."""
import asyncio
from datetime import datetime, timezone
import json
from uuid import uuid4

import httpx
from tools.verify_account import verification_headers
from apps.api.app.settings import ROOT, Settings

BASE = '/api/v1/dev/interaction-sessions'


async def frames(response):
    event, id, data = '', '', []
    async for line in response.aiter_lines():
        if not line:
            if data:
                yield id, event, json.loads('\n'.join(data))
            event, id, data = '', '', []
        elif line.startswith('id:'): id = line[3:].strip()
        elif line.startswith('event:'): event = line[6:].strip()
        elif line.startswith('data:'): data.append(line[5:].lstrip())


async def verify():
    settings = Settings()
    report = dict(task='T009', checked_at=datetime.now(timezone.utc).isoformat(), mode='real_http_and_sse')
    checks = {}
    token = uuid4().hex
    try:
        async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{settings.api_port}', trust_env=False,
            timeout=10, headers=verification_headers('student')) as client:
            key = {'Idempotency-Key': token + '-create'}
            response = await client.post(BASE, headers=key, json={})
            response.raise_for_status()
            accepted = response.json()
            id = accepted['session_id']
            report['session_id'] = id
            duplicate = await client.post(BASE, headers=key, json={})
            checks['create_idempotency'] = duplicate.status_code == 202 and duplicate.json() == accepted
            conflict = await client.post(BASE, headers=key, json={'label': 'different'})
            checks['idempotency_conflict_409'] = conflict.status_code == 409 and conflict.json()['code'] == 'IDEMPOTENCY_CONFLICT'
            initial = (await client.get(f'{BASE}/{id}')).json()
            url = accepted['events_url']
            async with client.stream('GET', url, headers={'Last-Event-ID': initial['cursor']}) as stream:
                stream.raise_for_status()
                submitted = await client.post(f'{BASE}/{id}/inputs', headers={'Idempotency-Key': token+'-input-1'},
                    json={'expected_revision': 1, 'answers': {'Q1': '通信验证已保存输入'}, 'cannot_answer': []})
                checks['input_accepted_202'] = submitted.status_code == 202
                async with asyncio.timeout(5):
                    cursor, _, first = await anext(frames(stream))
                checks['sse_uses_opaque_cursor'] = bool(cursor) and first['cursor'] == cursor and 'sequence' not in first
            saved = (await client.get(f'{BASE}/{id}')).json()
            checks['disconnect_does_not_cancel'] = saved['status'] == 'waiting_input' and saved['pending_questions'][0]['id'] == 'Q2'
            checks['submitted_input_persisted'] = len(saved['submissions']) == 1 and saved['submissions'][0]['answer'] == '通信验证已保存输入'
            replayed = []
            async with client.stream('GET', url, headers={'Last-Event-ID': cursor}) as stream:
                stream.raise_for_status()
                done = await client.post(f'{BASE}/{id}/inputs', headers={'Idempotency-Key': token+'-input-2'},
                    json={'expected_revision': 2, 'answers': {}, 'cannot_answer': ['Q2']})
                checks['cannot_answer_accepted'] = done.status_code == 202
                async with asyncio.timeout(5):
                    async for _, event, payload in frames(stream):
                        replayed.append((event, payload))
            checks['last_event_id_replays_only_later_events'] = [e for e, _ in replayed] == ['input.required', 'status.changed', 'run.completed']
            final = (await client.get(f'{BASE}/{id}')).json()
            checks['terminal_state_and_two_submissions'] = final['status'] == 'completed' and len(final['submissions']) == 2
            checks['http_input_not_reexecuted_by_sse'] = len(final['history']) == 6
            forbidden = await client.get(f'{BASE}/{id}', headers=verification_headers('teacher'))
            checks['other_identity_hidden_404'] = forbidden.status_code == 404
            invalid = await client.get(url, headers={'Last-Event-ID': 'invalid'})
            checks['invalid_cursor_410_before_stream'] = invalid.status_code == 410 and invalid.headers['content-type'].startswith('application/json')
            stale = await client.post(f'{BASE}/{id}/inputs', headers={'Idempotency-Key': token+'-stale'},
                json={'expected_revision': 1, 'answers': {'Q1': 'stale'}, 'cannot_answer': []})
            checks['stale_revision_409'] = stale.status_code == 409 and stale.json()['code'] == 'VERSION_CONFLICT'
            reopened = await client.get(url, headers={'Last-Event-ID': final['cursor']})
            checks['terminal_reconnect_does_not_repeat_events'] = reopened.status_code == 200 and 'event:' not in reopened.text
        report.update(status='passed' if all(checks.values()) else 'failed', checks=checks,
            scope='Development transport probe; no legal analysis or courtroom workflow/model executed.')
    except Exception as exc:
        report.update(status='failed', error_type=type(exc).__name__, checks=checks)
    target = ROOT / 'docs/validation/T009-http.json'
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report['status'] == 'passed'


if __name__ == '__main__':
    raise SystemExit(0 if asyncio.run(verify()) else 1)
