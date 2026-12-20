"""Tests for the structured multi-source material curriculum, case library, and floating Q&A assistant."""
from sqlalchemy.orm import Session
from tools.material_library import PACKAGE, import_library


def _auth(user_id: str) -> dict[str, str]:
    return {'Cookie': f'law_session=fixture-{user_id}'}


def test_material_course_bubbles_cases_and_assistant(api_client):
    client, connection, _app, _settings = api_client
    with Session(connection) as session, session.begin():
        import_library(session, PACKAGE)

    # 1. Curriculum index (Chapters 1..11)
    res = client.get('/api/v1/material-course', headers=_auth('student-1'))
    assert res.status_code == 200
    data = res.json()
    assert [c['number'] for c in data['chapters']] == list(range(1, 12))

    # 2. Crime detail: 背叛国家罪 (Ch2, Art 102) has un-fragmented overview_text + clean bubbles
    ch2 = next(c for c in data['chapters'] if c['number'] == 2)
    treason = next(cr for g in ch2['crime_groups'] for cr in g['crimes'] if cr['name'] == '背叛国家罪')
    t_res = client.get(f"/api/v1/material-course/{ch2['id']}/crimes/{treason['id']}", headers=_auth('student-1'))
    assert t_res.status_code == 200
    t_les = t_res.json()
    assert '勾结外国' in t_les['overview_text']
    assert t_les['lecture'] and len(t_les['lecture']['bubbles']) >= 2
    assert t_les['slides'] and len(t_les['slides']['bubbles']) >= 1
    assert t_les['textbook'] and len(t_les['textbook']['bubbles']) >= 1
    assert len(t_les['statutes']) == 1 and len(t_les['statutes'][0]['bubbles']) >= 1
    # Verify OCR garble and stray next-article text were stripped
    tb_joined = '\n'.join(p for b in t_les['textbook']['bubbles'] for p in b['paragraphs'])
    assert '笆＿芍' not in tb_joined
    stat_joined = '\n'.join(p for b in t_les['statutes'][0]['bubbles'] for p in b['paragraphs'])
    assert '分裂国家罪' not in stat_joined

    # 3. Case library index (大罪 -> 个罪 -> 案例) and bidirectional linking
    cases_res = client.get('/api/v1/material-course/cases', headers=_auth('student-1'))
    assert cases_res.status_code == 200
    cases_data = cases_res.json()
    assert cases_data['total_cases'] >= 70
    ch6_cases = next(c for c in cases_data['chapters'] if c['number'] == 6)
    assert len(ch6_cases['cases']) >= 4
    first_case = ch6_cases['cases'][0]
    detail_res = client.get(f"/api/v1/material-course/cases/{first_case['id']}", headers=_auth('student-1'))
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail['bubbles']) >= 1
    assert len(detail['linked_crimes']) >= 1

    # 4. Floating Q&A assistant status & fallback when unconfigured
    _app.state.settings.assistant_api_key = None
    st_res = client.get('/api/v1/assistant/status', headers=_auth('student-1'))
    assert st_res.status_code == 200 and st_res.json() == {'configured': False}
    chat_res = client.post('/api/v1/assistant/chat', headers=_auth('student-1'), json={'message': '导航', 'history': []})
    assert chat_res.status_code == 200 and chat_res.json()['configured'] is False
