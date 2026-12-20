"""M4 acceptance through FastAPI, the compiled LangGraph and isolated PostgreSQL."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session
from apps.api.app.settings import ROOT
from apps.api.app.storage.seed import import_bundle, load_bundle
from apps.api.app.analysis.graph import Extraction
from apps.api.app.storage.models import User

API='/api/v1'
TEACHER='teacher-1'
STUDENT='student-1'
TEXT='甲拿走手机。乙否认同意。金额不详。'


@pytest.fixture
def client(api_client):
    http,connection,_,_=api_client
    with Session(connection) as session, session.begin():
        import_bundle(session,load_bundle(ROOT/'content/seed'))
    return http


def get(http,path,user=TEACHER):
    return http.get(API+path,headers={'Cookie':'law_session=fixture-'+user})


def post(http,path,body,user=TEACHER,key=None):
    return http.post(API+path,json=body,headers={'Cookie':'law_session=fixture-'+user,'Idempotency-Key':key or uuid4().hex})


def start(http,user=TEACHER,**fields):
    response=post(http,'/analyses',dict(engine='local',**fields),user)
    assert response.status_code==202,response.text
    return '/analyses/'+response.json()['session_id']


def act(http,path,operation,body,user=TEACHER):
    version=get(http,path,user).json()['session']['revision']
    result=post(http,path+'/'+operation,dict(expected_revision=version,**body),user)
    assert result.status_code==202,result.text
    return get(http,path,user).json()


def test_guided_revision_and_immutable_history(client):
    path=start(client,text=TEXT)
    view=get(client,path).json()
    assert view['stage']=='confirm' and {f['status'] for f in view['facts']}=={'explicit','missing','disputed'}
    assert all(f['text'] in view['materials'][0]['text'] for f in view['facts'])
    view=act(client,path,'inputs',dict(answers={'confirm':'核对完毕'}))
    assert view['questions'][0]['id']=='Q.transfer'
    view=act(client,path,'inputs',dict(answers={'Q.transfer':'双方对交付范围说法不一。'}))
    assert view['questions'][0]['id']=='Q.intent'
    view=act(client,path,'inputs',dict(answers={},cannot_answer=['Q.intent']))
    assert view['session']['status']=='completed',view['message']
    v1=view['result']
    assert v1['unresolved'] and v1['general_issues'] and v1['engine']=='local'
    assert {p['crime_id'] for p in v1['candidates']}=={'CR01','CR02'}
    evidence={b['span']['id']:b['span']['text'] for b in v1['evidence']}
    cites=[c for p in v1['candidates'] for e in p['elements'] for c in e['citations']]
    assert cites and all(c['existence']=='verified' and evidence[c['span_id']]==c['quoted_text'] for c in cites)
    changed=[dict(f) for f in v1['facts']]
    changed[0].update(text='乙同意赠与手机。',status='user_supplement')
    view=act(client,path,'revisions',dict(facts=changed,reason='补充持有人陈述'))
    assert view['versions']==[1,2] and view['result']['parent_version']==1
    change=view['result']['fact_changes'][0]
    assert change['before']==v1['facts'][0] and change['after']==changed[0]
    assert get(client,path+'?version=1').json()['result']==v1
    assert get(client,path+'?version=3').status_code==404
    assert 'event: run.completed' in get(client,path+'/events').text
    assert [a['report_version'] for a in get(client,'/learning').json()['activities']]==[2,1]


def test_file_scope_and_missing_authority(client):
    hdr={'Cookie':'law_session=fixture-'+STUDENT,'Idempotency-Key':uuid4().hex}
    receipt=client.post(API+'/uploads',headers=hdr,files={'file':('note.txt',TEXT.encode(),'text/plain')}).json()
    uid=receipt['upload_id']
    assert get(client,'/analysis-cases',STUDENT).json()==[]
    assert post(client,'/analyses',dict(upload_ids=[uid]),'student-2').status_code==404
    assert post(client,'/analyses',dict(case=dict(id='C002',version=1)),STUDENT).status_code==404
    path=start(client,STUDENT,upload_ids=[uid],framework='three_stages',mode='direct')
    assert get(client,path,TEACHER).status_code==404 and get(client,path+'/events','student-2').status_code==404
    view=get(client,path,STUDENT).json()
    assert view['materials'][0]['title']=='note.txt'
    fake=dict(view['facts'][0],text='伪造原文')
    invalid=post(client,path+'/revisions',dict(expected_revision=view['session']['revision'],facts=[fake],reason='改写'),STUDENT)
    assert invalid.status_code==422
    view=act(client,path,'inputs',dict(answers={'confirm':'确认'}),STUDENT)
    assert view['result']['framework']=='three_stages' and view['result']['evidence']==[]
    assert all(len(p['elements'])==3 and all(e['state']=='insufficient' for e in p['elements']) for p in view['result']['candidates'])
    assert get(client,'/learning',STUDENT).json()['activities'][0]['analysis_id']==path.split('/')[-1]
    assert get(client,'/learning','student-2').json()['activities']==[]


def test_case_controls_replay_and_authorization(client,api_client):
    cases=get(client,'/analysis-cases').json()
    assert len(cases)>=3
    body=dict(case=dict(id='C002',version=1),engine='local')
    key=uuid4().hex
    first=post(client,'/analyses',body,key=key)
    assert first.status_code==202 and first.json()==post(client,'/analyses',body,key=key).json()
    path='/analyses/'+first.json()['session_id']
    assert post(client,path+'/inputs',dict(expected_revision=0,answers={'confirm':'x'})).status_code==409
    paused=act(client,path,'control',dict(operation='pause'))
    assert paused['session']['status']=='paused'
    resumed=act(client,path,'control',dict(operation='continue'))
    assert resumed['stage']=='confirm' and resumed['questions']==paused['questions']
    assert act(client,path,'control',dict(operation='cancel'))['session']['status']=='cancelled'
    with Session(api_client[1]) as db, db.begin():
        db.get(User,TEACHER).role='student'
    assert get(client,path).status_code==404 and get(client,'/analyses').json()==[]


@pytest.mark.parametrize('invalid',[False,True])
def test_structured_model_contract_and_recovery(client,api_client,invalid):
    import json
    class Model:
        config=SimpleNamespace(model='fixture')
        async def langgraph_structured(self,schema,messages,context):
            data=json.loads(messages[-1][1])
            if schema is Extraction:
                return schema(items=[dict(material='input.text',quote=TEXT,status='explicit')])
            paths=[]
            for crime in data['paths']:
                elements=[dict(name=n,state='insufficient',fact_ids=['unknown' if invalid else 'F1'],
                    span_ids=[],explanation='待核对') for n in data['elements']]
                paths.append(dict(crime_id=crime,elements=elements,contrary='检查不同解释',general='核实年龄',conditional_conclusion='条件未明'))
            return schema(paths=paths)
    service=api_client[2].state.analysis_service
    service.runtime=Model()
    result=post(client,'/analyses',dict(engine='model',text=TEXT,mode='direct'))
    path='/analyses/'+result.json()['session_id']
    view=act(client,path,'inputs',dict(answers={'confirm':'已核对'}))
    if invalid:
        assert view['session']['status']=='failed' and 'MODEL_OUTPUT_INVALID' in view['message']
        assert view['versions']==[]
        view=act(client,path,'control',dict(operation='use_local'))
    assert view['stage']=='report' and view['result']['engine']==('local' if invalid else 'model')


def test_out_of_scope_text(client):
    path=start(client,text='今日天气晴。',mode='direct')
    view=act(client,path,'inputs',dict(answers={'confirm':'已核对'}))
    assert not view['result']['candidates']
    assert any('未能定位' in s for s in view['result']['limits'])


def test_transfer_requires_more_than_payment_and_an_article_number(client):
    path=start(client,text='甲向乙转账。甲提及刑法第9999条。',mode='direct')
    view=act(client,path,'inputs',dict(answers={'confirm':'确认'}))
    report=view['result']
    fraud=next(p for p in report['candidates'] if p['crime_id']=='CR02')
    assert fraud['elements'][1]['state']=='insufficient'
    assert any('9999' in s for s in report['unresolved'])
    assert not any('9999' in b['span']['locator'] for b in report['evidence'])


def test_late_model_result_cannot_replace_cancellation(client,api_client):
    import asyncio
    from threading import Event
    from concurrent.futures import ThreadPoolExecutor

    started,release=Event(),Event()
    class DelayedModel:
        config=SimpleNamespace(model='delayed-fixture')
        async def langgraph_structured(self,schema,messages,context):
            started.set()
            await asyncio.to_thread(release.wait,10)
            return schema(items=[dict(material='input.text',quote=TEXT,status='explicit')])

    api_client[2].state.analysis_service.runtime=DelayedModel()
    with ThreadPoolExecutor() as pool:
        create=pool.submit(post,client,'/analyses',dict(engine='model',text=TEXT))
        try:
            assert started.wait(8)
            path='/analyses/'+get(client,'/analyses').json()[0]['id']
            cancelled=act(client,path,'control',dict(operation='cancel'))
        finally:
            release.set()
        assert create.result().status_code==202
    final=get(client,path).json()
    assert final['session']==cancelled['session'] and final['versions']==[] and final['facts']==[]
