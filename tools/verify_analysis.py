"""Exercise a running M4 API using synthetic texts. --live verifies the configured real model separately."""
import argparse
import json
from datetime import datetime, timezone
from time import monotonic, sleep
from uuid import uuid4

import httpx
from tools.verify_account import verification_headers
from apps.api.app.settings import ROOT, Settings


def run(live, resume=None):
    settings=Settings()
    report=dict(task='M4',checked_at=datetime.now(timezone.utc).isoformat(),engine='model' if live else 'local',cases=[])
    with httpx.Client(base_url=f'http://127.0.0.1:{settings.api_port}/api/v1/',headers=verification_headers('teacher'),
                      timeout=15,trust_env=False) as http:
        def post(path,body):
            return http.post(path,json=body,headers={'Idempotency-Key':uuid4().hex}).raise_for_status().json()

        def snapshot(path):
            deadline=monotonic()+195
            while True:
                view=http.get(path).raise_for_status().json()
                if view['session']['status']!='running':
                    return view
                if monotonic()>=deadline:
                    raise TimeoutError('分析步骤超过等待时间')
                sleep(.65)

        def advance(path,v,route,body):
            post(path+'/'+route,dict(expected_revision=v['session']['revision'],**body))
            return snapshot(path)

        cases=[('new-property','甲拿走手机。乙否认同意。金额不详。',{'CR01'}),
               ('alternative','甲谎称收费，乙误信并自行转账。材料提及刑法第9999条。',{'CR02'}),
               ('outside','课堂讨论天气晴朗。',set())]
        for name,text,expected in cases[:1] if live else cases:
            path='analyses/'+(str(resume) if resume else post('analyses',dict(text=text,mode='guided',engine=report['engine']))['session_id'])
            v=snapshot(path)
            if live:
                report['model']=v['manifest']['model']
            failed=None
            questions=[]
            while v['session']['status']!='completed':
                if v['session']['status']=='failed' and live and not failed:
                    failed=dict(stage=v['stage'],message=v['message'])
                    v=advance(path,v,'control',{'operation':'use_local'})
                elif v['stage']=='confirm':
                    v=advance(path,v,'inputs',{'answers':{'confirm':'已核对'}})
                elif v['stage']=='question' and len(questions)<2:
                    q=v['questions'][0]['id']
                    questions.append(q)
                    v=advance(path,v,'inputs',{'answers':{},'cannot_answer':[q]})
                else:
                    raise RuntimeError('unexpected analysis state: '+v['session']['status'])
            r=v['result']
            refs={b['span']['id']:b['span']['text'] for b in r['evidence']}
            cites=[c for p in r['candidates'] for e in p['elements'] for c in e['citations']]
            ids={p['crime_id'] for p in r['candidates']}
            checks=dict(candidates=expected<=ids if expected else not ids,
                        traceable_facts=all(f['material_ids'] and any(f['text'] in m['text'] for m in v['materials']
                            if m['id'] in f['material_ids']) for f in r['facts']),
                        references=all(refs.get(c['span_id'])==c['quoted_text'] and c['existence']=='verified' for c in cites),
                        limited=bool(r['limits']),citations_present=not expected or bool(cites))
            if name=='alternative':
                checks['unregistered_reference_reported']=any('9999' in s for s in r['unresolved'])
            if name=='new-property' and not live:
                checks['conditional_exit']=len(questions)==1 and bool(r['unresolved'])
            if live:
                report['provider_failure']=failed
                report['recovery_completed']=bool(failed and r['engine']=='local')
                checks['live_model_report']=not failed and r['engine']=='model'
            report['cases'].append(dict(name=name,report_version=r['ref']['version'],case=v['manifest']['case'],
                sources=v['manifest']['sources'],facts=len(r['facts']),citations=len(cites),questions=questions,checks=checks))
    report['passed']=all(all(case['checks'].values()) for case in report['cases'])
    target=ROOT/'docs/validation'/('M4-live.json' if live else 'M4-analysis.json')
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps(dict(report=target.name,passed=report['passed'],failure=report.get('provider_failure')),ensure_ascii=True))
    return report['passed']


if __name__=='__main__':
    from uuid import UUID
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--resume',type=UUID,help='Continue a synthetic live verification session')
    args=parser.parse_args()
    raise SystemExit(0 if run(args.live,args.resume) else 1)
