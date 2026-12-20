"""M3 acceptance uses actual PostgreSQL with isolated per-test course releases."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from apps.api.app.settings import ROOT
from apps.api.app.storage.models import CourseEdition, LearningRecordRow, User
from apps.api.app.storage.seed import import_bundle, load_bundle, SeedConflict
from apps.api.app.study.editions import import_course
from apps.api.app.study.tutor import TopicChoice
from apps.api.app.runtime.config import RuntimeFailure

BASE = '/api/v1'
T = {'Cookie':'law_session=fixture-teacher-1'}
S = {'Cookie':'law_session=fixture-student-1'}
OTHER = {'Cookie':'law_session=fixture-student-2'}
QUESTION = dict(crime_id='CR01',edition=1,question='借用手机后离开，先核实什么？',depth='review')
ATTEMPT = dict(exercise=dict(id='EX01',version=1),answer='手机外壳颜色')


def post(client,path,body,actor=S,key=None):
    return client.post(BASE+path,headers={**actor,'Idempotency-Key':key or uuid4().hex},json=body)


@pytest.fixture
def course(api_client):
    client,connection,app,_ = api_client
    with Session(connection) as db, db.begin():
        import_bundle(db,load_bundle(ROOT/'content/seed'))
        assert import_course(db)=='inserted'
    return client,connection,app


def release(client,version=1):
    path = f'/study-editions/{version}'
    sheet = client.get(BASE+path+'/review',headers=T).json()
    response = post(client,path+'/release',{'checksum':sheet['checksum']},T)
    assert response.status_code == 200,response.text
    return sheet


def test_release_scope_and_outline(course):
    client,connection,_ = course
    assert client.get(BASE+'/catalog').status_code==401
    assert client.get(BASE+'/catalog',headers=S).json()['crimes']==[]
    assert client.get(BASE+'/crimes/CR01?edition=1',headers=S).status_code==404
    assert client.get(BASE+'/study-editions/1/review',headers=S).status_code==403
    assert post(client,'/study-editions/1/release',dict(checksum='0'*64),S).status_code==403
    assert post(client,'/study-editions/1/release',dict(checksum='0'*64),T).status_code==409
    release(client)
    index=client.get(BASE+'/catalog',headers=S).json()
    assert sum(map(len,index['outline'].values()))==24 and len(index['crimes'])==2 and len(index['knowledge_points'])==4
    card=client.get(BASE+'/crimes/CR02',headers=S).json()
    assert card['review']['reviewer_id']=='teacher-1' and card['related_crime_ids']==['CR01']
    assert len(card['points'])==2 and len(card['exercises'])==3
    assert set(card['points'][0]['levels'])=={'intro','review','advanced'}
    assert {e['kind'] for e in card['evidence']}=={'statute','commentary'}
    assert not {'reference','rationale','criteria'} & card['exercises'][0].keys()
    assert client.get(BASE+'/crimes/CR03',headers=S).status_code==404
    assert client.get(BASE+'/sources/CL266/versions/1',headers=S).status_code==404
    with Session(connection) as db, db.begin():
        assert import_course(db)=='unchanged'
        assert db.get(CourseEdition,1).reviewer_id=='teacher-1'


def test_pair_levels_share_located_evidence(course):
    client,_,_=course
    release(client)
    views=[post(client,'/comparisons?edition=1',{'crime_ids':['CR02','CR01'],'depth':d}).json()
           for d in ('intro','review','advanced')]
    assert len({v['answer'] for v in views})==3
    assert views[0]['evidence']==views[1]['evidence']==views[2]['evidence']
    for d in views[0]['dimensions']:
        assert set(d['sides'])=={'CR01','CR02'} and d['check']
        assert set(d['source_ids']) <= {e['span']['id'] for e in views[0]['evidence']}
    assert post(client,'/comparisons',{'crime_ids':['CR01','CR01']}).status_code==422
    assert post(client,'/comparisons',{'crime_ids':['CR01','CR03']}).status_code==404


def test_guidance_control_and_replay(course):
    client,_,_=course
    guide=release(client)['pack']['lessons'][0]['guides']['KP01']
    assert post(client,'/study',QUESTION|{'reveal_answer':True}).status_code==422
    start=post(client,'/study',QUESTION,key='start-key-1')
    assert start.status_code==200,start.text
    first=start.json()
    assert first['answer']==guide['hints'][0] and guide['explanation'] not in start.text
    assert guide['hints'][1] not in start.text and not first['revealed']
    path='/study/'+first['session_id']
    assert client.get(BASE+path,headers=OTHER).status_code==404
    step={'action':'hint','expected_step':1,'reply':'需要核对实际控制。'}
    a=post(client,path+'/steps',step,key='hint-key-1')
    assert a.status_code==200 and guide['hints'][1] in a.json()['answer']
    assert guide['explanation'] not in a.text
    assert post(client,path+'/steps',step,key='hint-key-1').json()==a.json()
    assert post(client,path+'/steps',step).status_code==409
    assert post(client,path+'/steps',step|{'expected_step':2}).status_code==409
    final=post(client,path+'/steps',{'action':'reveal','expected_step':2}).json()
    assert final['revealed'] and guide['explanation'] in final['answer'] and len(final['dialogue'])==3
    assert final==client.get(BASE+path,headers=S).json()
    assert post(client,'/study',QUESTION,key='start-key-1').json()==first
    assert post(client,'/study',QUESTION|{'mode':'direct'}).json()['revealed']
    assert post(client,'/study',QUESTION|{'question':'天气预报'}).status_code==422


def test_topic_model_only_receives_public_question_titles(course):
    client,_,app=course
    sheet=release(client)
    class Router:
        async def langgraph_structured(self,schema,messages,context):
            assert context.owner_id=='student-1'
            assert sheet['pack']['lessons'][0]['guides']['KP01']['explanation'] not in str(messages)
            return TopicChoice(point_id='KP01')
    app.state.model_runtime=Router()
    try:
        assert post(client,'/study',QUESTION|{'question':'持有与占有在这一题里有何区别？'}).json()['point_id']=='KP01'
    finally:
        app.state.model_runtime=None


def test_free_question_uses_course_text_when_provider_unavailable(course):
    client,_,app=course
    release(client)
    class Offline:
        async def langgraph_structured(self,*args):
            raise RuntimeFailure('MODEL_UNAVAILABLE')
    app.state.model_runtime=Offline()
    try:
        response=post(client,'/study',QUESTION|{'question':'持有人递出设备后一直守在旁边，这个细节与谁还能支配物品有什么关系？'})
        assert response.status_code==200,response.text
        assert response.json()['routing']=='local_retrieval' and response.json()['point_id']=='KP01'
        assert not response.json()['revealed']
    finally:
        app.state.model_runtime=None


@pytest.mark.parametrize('exercise,answer,result',[
    ('EX01','手机外壳颜色','retry'),('EX01','借用人离开时，持有人能否继续控制手机','correct'),
    ('EX02','CL264.s1','correct'),('EX02','wrong','retry'),('EX03','若只是借用，需核对控制范围。','self_review')])
def test_exercise_persists_answer_and_version(course,exercise,answer,result):
    client,connection,_=course
    release(client)
    req=dict(exercise=dict(id=exercise,version=1),answer=answer)
    response=post(client,'/exercises/attempts',req,key='exercise-retry')
    assert response.status_code==200,response.text
    view=response.json()
    assert view['result']==result and view['answer']==answer and view['reference'] and view['criteria']
    assert post(client,'/exercises/attempts',req,key='exercise-retry').json()==view
    assert post(client,'/exercises/attempts',req|{'answer':'Changed'},key='exercise-retry').status_code==409
    row,=client.get(BASE+'/learning',headers=S).json()['activities']
    assert row['edition']==1 and row['point_id']==view['knowledge_ids'][0] and row['answer']==answer
    assert client.get(BASE+'/learning',headers=OTHER).json()['activities']==[]
    with Session(connection) as db:
        assert db.scalar(select(func.count()).select_from(LearningRecordRow))==1


def test_concurrent_attempts_and_steps(course):
    client,_,_=course
    release(client)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:post(client,'/exercises/attempts',ATTEMPT,key='one-command').json(),range(2)))
    assert results[0]['attempt_id']==results[1]['attempt_id']
    state=post(client,'/study',QUESTION).json()
    path='/study/'+state['session_id']+'/steps'
    with ThreadPoolExecutor(2) as pool:
        statuses=list(pool.map(lambda _:post(client,path,{'action':'hint','expected_step':1}).status_code,range(2)))
    assert sorted(statuses)==[200,409]


def test_frozen_edition_after_new_release(course,tmp_path):
    client,connection,_=course
    release(client)
    attempt=post(client,'/exercises/attempts',ATTEMPT).json()
    data=json.loads((ROOT/'content/courses/property-v1.json').read_bytes())
    data['lessons'][0]['overview']='第二版的概览'
    path=tmp_path/'edition.json'
    path.write_text(json.dumps(data,ensure_ascii=False),'utf-8')
    with pytest.raises(SeedConflict):
        with Session(connection) as db,db.begin():
            import_course(db,path)
    data['version']=2
    path.write_text(json.dumps(data,ensure_ascii=False),'utf-8')
    with Session(connection) as db,db.begin():
        import_course(db,path)
    assert client.get(BASE+'/catalog',headers=S).json()['edition']==1
    release(client,2)
    assert client.get(BASE+'/crimes/CR01',headers=S).json()['overview']=='第二版的概览'
    assert client.get(BASE+'/crimes/CR01?edition=1',headers=S).json()['overview']!='第二版的概览'
    assert client.get(BASE+'/learning',headers=S).json()['activities'][0]['edition']==attempt['exercise']['version']==1


def test_preview_not_exposed_after_role_change(course):
    client,connection,_=course
    state=post(client,'/study',QUESTION,T).json()
    with Session(connection) as db,db.begin():
        db.get(User,'teacher-1').role='student'
    assert client.get(BASE+'/study/'+state['session_id'],headers=T).status_code==404
    assert client.get(BASE+'/learning',headers=T).json()['activities']==[]
