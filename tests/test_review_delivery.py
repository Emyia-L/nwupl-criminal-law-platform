from io import BytesIO
from uuid import uuid4
from docx import Document
from sqlalchemy.orm import Session
from apps.api.app.settings import ROOT
from apps.api.app.storage.seed import import_bundle, load_bundle
from apps.api.app.study.expansion import expansion
from apps.api.app.study.editions import import_course

T = {'Cookie':'law_session=fixture-teacher-1'}
S = {'Cookie':'law_session=fixture-student-1'}
BASE = "/api/v1"


def post(c, path, body=None, actor=T, key=None):
    return c.post(BASE + path, json=body or {}, headers={**actor, "Idempotency-Key": key or uuid4().hex})


def get(c, path, actor=T):
    return c.get(BASE + path, headers=actor)


def test_review_rehearsal_and_exports(api_client):
    c, conn, _, _ = api_client
    with Session(conn) as db, db.begin():
        import_bundle(db, load_bundle(ROOT / "content/seed"))

    def finish(path):
        for _ in range(17):
            v = get(c, path).json()
            if v["status"] == "completed":
                return
            data = dict(operation="step", expected_revision=v["revision"])
            if v["status"] == "waiting_input":
                data.update(
                    operation="speak",
                    role=v["role"],
                    text="因为记录未能排除其他解释，请核对材料和主观故意。",
                    material_id="C001.M1",
                )
            assert post(c, path + "/commands", data).status_code == 202
        assert False, "庭审未结束"

    id = post(
        c,
        "/trials",
        dict(mode="student_defender", reviewed_script=True, package=dict(id="C001.trial", version=1)),
    ).json()["session_id"]
    path = "/trials/" + id
    finish(path)
    r = post(c, path + "/evaluate")
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["total"] is not None and 0 < a["coverage"] <= 1
    v = get(c, path + "/review").json()
    student = {e["id"] for e in v["events"] if e["student"]}
    assert all(set(i["event_ids"]) <= student for i in a["items"])
    ep = "/evaluations/" + a["evaluation_id"] + "/corrections"
    body = dict(
        expected_evaluation_id=a["evaluation_id"], items=a["items"], reason="已核对学生陈述和量表锚点。"
    )
    assert post(c, ep, body, S).status_code == 403
    assert post(c, ep, body).status_code == 201
    assert post(c, ep, body).status_code == 409
    assert get(c, path + "/review", S).status_code == 404
    f = post(c, path + "/forks", dict(checkpoint_id=v["checkpoints"]["5"], reason="重练调查阶段"))
    assert f.status_code == 202, f.text
    child = "/trials/" + f.json()["session_id"]
    assert get(c, child).json()["history"] == get(c, path).json()["history"][:5]
    finish(child)
    assert post(c, child + "/evaluate").status_code == 200
    assert get(c, child + "/review").json()["comparison"]["same_conditions"]
    assert len(get(c, path + "/review").json()["evaluations"]) == 2
    for fmt in ("json", "docx"):
        x = post(c, "/exports", dict(session_id=id, kind="review", format=fmt))
        assert x.status_code == 202, x.text
        url = x.json()["download_url"]
        assert c.get(url, headers=S).status_code == 404
        blob = c.get(url, headers=T)
        if fmt == "docx":
            assert len(Document(BytesIO(blob.content)).paragraphs) > 20
        else:
            assert "role_private" not in blob.text and "private_materials" not in blob.text


def test_expanded_matrix_and_editor(api_client):
    c, conn, _, _ = api_client
    with Session(conn) as db, db.begin():
        import_bundle(db, load_bundle(ROOT / "content/seed"))
        import_course(db)
        expansion(db)
    cat = get(c, "/catalog").json()
    assert (
        len(cat["crimes"]) == 24
        and len(get(c, "/analysis-cases").json()) == 36
        and len(get(c, "/court-packages").json()) == 8
    )
    pack = get(c, "/study-editions/2/review").json()["pack"]
    assert sum(len(l["exercises"]) for l in pack["lessons"]) == 72 and len(pack["comparisons"]) == 8
    assert not get(c, "/catalog", S).json()["crimes"]
    case = get(c, "/admin/content/C004?kind=case&version=1").json()["content"]
    edit = dict(expected_version=1, content={**case, "title": "更新后的标题"})
    assert post(c, "/admin/content", edit, S).status_code == 403
    response = post(c, "/admin/content", edit)
    assert response.status_code == 201, response.text
    assert get(c, "/cases/C004/versions/2", S).status_code == 404
    assert (
        post(
            c, "/admin/content/C004/publish?kind=case", dict(expected_version=2, review_note="已核对")
        ).status_code
        == 200
    )
    assert get(c, "/cases/C004/versions/2", S).json()["title"] == "更新后的标题"
    assert get(c, "/admin/content/C004?kind=case&version=1").json()["content"]["title"] == case["title"]


def test_student_freeze_and_private_rubric_boundary(api_client):
    c,conn,app,_=api_client
    with Session(conn) as db,db.begin():import_bundle(db,load_bundle(ROOT/'content/seed'))
    def publish(kind,id,version=1):
        r=post(c,f'/admin/content/{id}/publish?kind={kind}',dict(expected_version=version,review_note='测试 schema 内审核'))
        assert r.status_code==200,r.text
    for kind,id in [('case','C001'),('source','CL264'),('source','JI_THEFT'),('rubric','RUBRIC.defender'),('rubric','RUBRIC.prosecutor')]:
        publish(kind,id)
    for role in ('judge','prosecutor','defender','witness'):publish('role_card','C001.'+role)
    publish('trial_package','C001.trial')
    started=post(c,'/trials',dict(mode='student_defender',package=dict(id='C001.trial',version=1)),S)
    assert started.status_code==202,started.text
    path='/trials/'+started.json()['session_id']
    rubric=get(c,'/admin/content/RUBRIC.defender?kind=rubric&version=1').json()['content']
    assert post(c,'/admin/content',dict(expected_version=1,content=rubric)).status_code==201
    publish('rubric','RUBRIC.defender',2)
    for _ in range(14):
        v=get(c,path,S).json()
        body=dict(operation='step',expected_revision=v['revision'])
        if v['status']=='waiting_input':body.update(operation='speak',role='defender',text='请核实证据与其他解释。')
        assert post(c,path+'/commands',body,S).status_code==202
    class Fixture:
        async def langgraph_structured(self,schema,messages,ctx):
            import json
            task=json.loads(messages[-1][1]);eid=next(iter(task['student']))
            return schema(items=[dict(criterion_id=x['id'],level=2,observed=True,event_ids=[eid],reason='已引用学生陈述',improvement='核对所引材料') for x in task['rubric']['criteria']])
    original=app.state.model_runtime
    try:
        app.state.model_runtime=Fixture()
        a=post(c,path+'/evaluate?model=true',actor=S)
    finally:app.state.model_runtime=original
    assert a.status_code==200,a.text
    assert a.json()['rubric']['version']==1 and a.json()['engine']=='模型初评'
    assert 'anchors' not in a.text
    assert 'anchors' in get(c,path+'/review',T).text
    exp=post(c,'/exports',dict(session_id=started.json()['session_id'],kind='review',format='json'),S)
    blob=c.get(exp.json()['download_url'],headers=S)
    assert blob.status_code==200 and 'anchors' not in blob.text and 'private_materials' not in blob.text
    with Session(conn) as db,db.begin():import_bundle(db,load_bundle(ROOT/'content/seed'))
