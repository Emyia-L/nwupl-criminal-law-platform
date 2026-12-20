"""Exercise the running course APIs. --live also sends one synthetic topic-routing question."""
import argparse
import json
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from tools.verify_account import verification_headers
from apps.api.app.settings import ROOT, Settings


def run(live):
    settings = Settings()
    base = f'http://127.0.0.1:{settings.api_port}/api/v1'
    teacher = verification_headers('teacher')
    student = verification_headers('student')
    checks = {}
    with httpx.Client(base_url=base,trust_env=False,timeout=90) as http:
        index = http.get('catalog',headers=teacher).raise_for_status().json()
        card = http.get('crimes/CR01',headers=teacher,params={'edition':index['edition']}).raise_for_status().json()
        checks['card_has_points_and_exercises'] = bool(card['points'] and card['exercises'])
        checks['answer_key_withheld'] = all('reference' not in e and 'criteria' not in e for e in card['exercises'])
        checks['student_review_denied'] = http.get(f"study-editions/{index['edition']}/review",headers=student).status_code==403
        checks['comparison_has_evidence'] = bool(http.post('comparisons',headers=teacher,
            params={'edition':index['edition']},json={'crime_ids':['CR01','CR02'],'depth':'advanced'}).raise_for_status().json()['evidence'])
        if live:
            # The routing field distinguishes a real model selection from offline recovery.
            response = http.post('study',headers={**teacher,'Idempotency-Key':uuid4().hex},
                json=dict(crime_id='CR01',edition=index['edition'],depth='intro',mode='guided',
                question='持有人递出设备后一直守在旁边，这个细节与谁还能支配物品有什么关系？'))
            observed=response.json()
            checks['live_model_selected_expected_topic'] = (response.status_code==200 and
                observed['point_id']=='KP01' and observed['routing']=='model')
            checks['live_guidance_starts_hidden'] = response.status_code==200 and not response.json()['revealed']
    report = dict(task='M3',checked_at=datetime.now(timezone.utc).isoformat(),edition=index['edition'],
                  review=index['review']['status'],scope='live_model_and_http' if live else 'read_only_http',
                  checks=checks,passed=all(checks.values()))
    if live:
        report.update(http_status=response.status_code,routing=observed.get('routing'),error_code=observed.get('code'))
    name = 'M3-live.json' if live else 'M3-http.json'
    (ROOT/'docs/validation'/name).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps(report,ensure_ascii=True))
    return report['passed']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    raise SystemExit(0 if run(parser.parse_args().live) else 1)
