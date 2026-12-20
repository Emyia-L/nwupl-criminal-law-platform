"""M2 acceptance through the production API, isolated PostgreSQL schemas and real parsers."""
from io import BytesIO
from zipfile import ZipFile
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
from sqlalchemy.orm import Session

from apps.api.app.settings import ROOT
from apps.api.app.research.ingest import extract
from apps.api.app.storage.seed import load_bundle, import_bundle, SeedConflict, digest
from apps.api.app.storage.models import ContentVersion
from contracts.models import LegalSource, VersionRef
from tools.import_source import register
from tools.evaluate_retrieval import evaluate

TEACHER = {'Cookie':'law_session=fixture-teacher-1'}
STUDENT = {'Cookie':'law_session=fixture-student-1'}
BASE = '/api/v1'
REF = VersionRef(id='fixture', version=1)


def make_docx():
    data = BytesIO()
    with ZipFile(data, 'w') as archive:
        archive.writestr('word/document.xml',
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:r><w:t>first</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>table cell</w:t>'
            '</w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
    return data.getvalue()


def make_pdf(with_text):
    writer = PdfWriter()
    page = writer.add_blank_page(width=250, height=250)
    if with_text:
        name = NameObject
        font = DictionaryObject({name('/Type'):name('/Font'),name('/Subtype'):name('/Type1'),
                                 name('/BaseFont'):name('/Helvetica')})
        page[name('/Resources')] = DictionaryObject({name('/Font'):DictionaryObject({name('/F1'):font})})
        stream = DecodedStreamObject()
        stream.set_data(b'BT /F1 12 Tf 20 100 Td (Located page one) Tj ET')
        page[name('/Contents')] = writer._add_object(stream)
        writer.add_blank_page(width=250, height=250)
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


@pytest.mark.parametrize('filename,data,status,fragment', [
    ('handout.docx', make_docx(), 'parsed', '正文第 2 段'),
    ('lecture.pdf', make_pdf(True), 'parsed', '第 1 页'),
    ('scan.pdf', make_pdf(False), 'unsupported', '扫描件'),
    ('broken.docx', b'broken', 'failed', '已保留原件'),
    ('unknown.bin', b'?', 'unsupported', '已保留原件'),
    ('empty.txt', b'  ', 'unsupported', '未提取到正文'),
    ('lesson.txt', '第一条 课堂观察。\n第二行'.encode('utf-16'), 'parsed', '第一条'),
])
def test_format_and_locations(filename, data, status, fragment):
    outcome, note, spans = extract(filename, data, REF)
    assert outcome == status
    assert fragment in note or any(fragment in s.locator for s in spans)
    if filename == 'lecture.pdf':
        assert spans[0].text == 'Located page one' and spans[0].page == 1 and '空白页：2' in note
    if filename.endswith('handout.docx'):
        assert [s.text for s in spans] == ['first','table cell']


def lookup(client, headers=STUDENT, **body):
    response = client.post(BASE+'/sources/search', headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()['items']


def check(client, body, headers=STUDENT):
    response = client.post(BASE+'/sources/check-citation', headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_personal_material_end_to_end_and_isolation(api_client):
    client, _, _, _ = api_client
    original = '首段背景。\n第一条 样本应当密封。\n例外条件另行登记。'.encode()
    headers = {**STUDENT,'Idempotency-Key':uuid4().hex}
    def send(data):
        return client.post(BASE+'/uploads', headers=headers, files={'file':('笔记.txt',data)})
    response = send(original)
    assert response.status_code == 202, response.text
    receipt = response.json()
    assert send(original).json() == receipt
    assert send(b'different').status_code == 409
    path = BASE+'/uploads/'+receipt['upload_id']
    assert client.get(path, headers=STUDENT).json() == receipt
    assert client.get(path+'/original', headers=STUDENT).content == original
    assert client.get(path+'/original', headers=TEACHER).status_code == 404
    assert not lookup(client, TEACHER, query='笔记.txt')
    hit, = lookup(client, query='第1条')
    assert hit['source']['filename'] == '笔记.txt'
    span = hit['span']
    req = dict(span_id=span['id'],source=span['source'],quoted_text=span['text'],claim=span['text'])
    result = check(client,req)
    assert (result['existence'],result['support']) == ('verified','supports')
    assert [s['id'] for s in result['context']] == receipt['material_ids']
    assert check(client, req | {'claim':'天气晴朗，明日放假。'})['support'] == 'uncertain'
    assert check(client, req | {'claim':'样本应当密封，因此可以直接定案。'})['support'] == 'uncertain'
    assert check(client, req | {'claim':'样本应当密封','quoted_text':'样本应当密封'})['support'] == 'uncertain'
    assert check(client, req | {'claim':span['text'].replace('应当','不应当')})['support'] == 'unsupported'
    assert check(client, req | {'quoted_text':'样本无需密封。'})['existence'] == 'invalid'
    assert check(client, req | {'source':span['source'] | {'version':2}})['existence'] == 'invalid'
    hidden = check(client,req,TEACHER)
    assert hidden['existence'] == 'invalid' and hidden['context'] == [] and hidden['source'] is None


def test_unreadable_original_survives_without_search_hits(api_client):
    client, _, _, _ = api_client
    data = make_pdf(False)
    receipt = client.post(BASE+'/uploads',headers={**STUDENT,'Idempotency-Key':uuid4().hex},
                          files={'file':('扫描.pdf',data)}).json()
    assert receipt['status'] == 'unsupported' and not receipt['material_ids']
    assert lookup(client,query='扫描.pdf') == []
    assert client.get(BASE+'/uploads/'+receipt['upload_id']+'/original',headers=STUDENT).content == data
    assert client.get(BASE+'/uploads',headers=STUDENT).json()[0]['status'] == 'unsupported'
    assert client.get(BASE+'/uploads',headers=TEACHER).json() == []


def test_catalog_versions_and_retrieval_context(api_client):
    client, connection, _, _ = api_client
    with Session(connection) as session, session.begin():
        import_bundle(session,load_bundle(ROOT/'content/seed'))
    source = LegalSource.model_validate_json((ROOT/'content/seed/sources/CL264.json').read_bytes())
    v2 = source.model_dump(mode='json')
    v2['ref']['version'] = 2
    v2.update(effective_on='2020-01-01', effective_until='2020-12-31', jurisdiction='课堂样本')
    v2['spans'][0].update(id='test.v2.span', source=v2['ref'],text='版本二测试片段')
    value = LegalSource.model_validate(v2)
    with Session(connection) as session, session.begin():
        assert register(session,value) == 'inserted'
        assert register(session,value) == 'unchanged'
    v2['title'] = '同版冲突'
    with pytest.raises(SeedConflict):
        with Session(connection) as session, session.begin():
            register(session,LegalSource.model_validate(v2))
    v2['ref']['version'] = 3
    with pytest.raises(SeedConflict):
        with Session(connection) as session, session.begin():
            register(session,LegalSource.model_validate(v2))
    path = BASE+'/sources'
    assert client.get(path,headers=STUDENT).json() == []
    entries = client.get(path,headers=TEACHER).json()
    assert len(entries) == 9
    assert {'synthetic_case','commentary','statute','judicial_interpretation'} <= {e['category'] for e in entries}
    assert client.get(path+'/CL264/versions/3',headers=TEACHER).status_code == 404
    assert client.get(path+'/CL264/versions/2',headers=STUDENT).status_code == 404
    assert client.get(path+'/CL264/versions/2',headers=TEACHER).json()['spans'][0]['text'] == '版本二测试片段'
    for when, expected in [('2019-01-01','早于'),('2021-01-01','晚于'),('2020-06-01','须核对')]:
        hit, = lookup(client,TEACHER, query='刑法第264条',source_version_ids=['CL264:v2'],
                      occurred_on=when,jurisdiction='测试地区')
        assert expected in hit['applicability_note'] and '测试地区' in hit['applicability_note']
    assert {h['span']['source']['version'] for h in lookup(client,TEACHER,query='第264条')} == {1,2}
    assert lookup(client,TEACHER,query='第264条',occurred_on='2019-12-01',limit=1)[0]['span']['source']['version'] == 1
    assert lookup(client,TEACHER,query='诈骗')[0]['span']['source']['id'] == 'CL266'
    assert lookup(client,TEACHER,query='刑法第9999条') == []
    assert lookup(client,TEACHER,query='诈骗罪')[0]['span']['source']['id'] == 'CL266'
    assert client.get(path).status_code == 401
    assert client.post(path+'/search',headers=STUDENT,json={'query':'测试','teacher':True}).status_code == 422


def test_fixed_retrieval_judgments():
    report = evaluate()
    assert report['passed'], report['queries']


@pytest.mark.parametrize('name,data,position', [
    ('讲义.docx', make_docx(), '正文第 2 段'),
    ('讲义.pdf', make_pdf(True), '第 1 页'),
    ('长笔记.txt', '\n'.join(f'学生笔记 {i}' for i in range(70)).encode(), '第 70 行'),
])
def test_upload_browse_entire_version(api_client,name,data,position):
    client, _, _, _ = api_client
    receipt = client.post(BASE+'/uploads',headers={**STUDENT,'Idempotency-Key':uuid4().hex},
                          files={'file':(name,data)}).json()
    assert receipt['status'] == 'parsed'
    params = dict(source_id=receipt['upload_id'], version=1, category='user_material')
    response = client.get(BASE+'/sources/passages',headers=STUDENT,params=params)
    assert response.status_code == 200
    assert position in response.json()['spans'][-1]['locator']
    assert client.get(BASE+'/sources/passages',headers={'Cookie':'law_session=fixture-student-2'},params=params).status_code == 404
    assert client.get(BASE+'/uploads/'+receipt['upload_id']+'/original',headers=STUDENT).content == data


def test_reviewed_public_sources_have_distinct_provenance(api_client):
    client, connection, _, _ = api_client
    template = LegalSource.model_validate_json((ROOT/'content/seed/sources/CL264.json').read_bytes())
    with Session(connection) as session, session.begin():
        for kind in ('case','course_material'):
            payload = template.model_dump(mode='json')
            payload.update(kind=kind, ref={'id':kind,'version':1}, title=kind,
                review=dict(status='published',reviewer_id='teacher-1',reviewed_at='2026-12-12T00:00:00Z'))
            payload['spans'][0].update(id=kind+'.s1',source=payload['ref'],text='供测试的公开片段。')
            session.add(ContentVersion(kind='source',id=kind,version=1,status='published',access_scope='public',
                                       payload=payload,checksum=digest(payload)))
    entries = client.get(BASE+'/sources',headers=STUDENT).json()
    assert {e['category'] for e in entries} == {'official_case','course_material'}
    assert all(e['review']['reviewer_id']=='teacher-1' and e['provenance'].startswith('https://') for e in entries)

def test_verified_reading_with_optional_source_and_passage_links(api_client, tmp_path):
    import gzip
    from tools.material_library import import_library

    client, connection, _, _ = api_client
    source = LegalSource.model_validate_json((ROOT/'content/seed/sources/CL264.json').read_bytes())
    data = source.model_dump(mode='json')
    data.update(ref={'id':'reading.test','version':1}, title='课程讲义', filename='讲义.docx',
                kind='course_material', url='  ', review=dict(status='published',
                reviewer_id='project_owner', reviewed_at='2026-12-17T08:00:00Z'))
    data['spans'] = [dict(id='reading.test.1', source=data['ref'], locator='正文第1段', text='案例材料。'),
                     dict(id='reading.test.2', source=data['ref'], locator='正文第2段', text='原文链接。',
                          urls=['https://example.org/case/1'])]
    reading = LegalSource.model_validate(data)
    package = tmp_path/'readings.gz'
    with gzip.open(package,'wt',encoding='utf8') as stream:
        stream.write(reading.model_dump_json()+'\n')
    with Session(connection) as session, session.begin():
        assert import_library(session,package)['inserted'] == 1
        assert import_library(session,package)['unchanged'] == 1
    result = lookup(client,query='讲义.docx',category='course_material')
    assert len(result) == 2 and all(item['source']['provenance'] is None for item in result)
    assert not result[0]['span'].get('urls')
    assert result[1]['span']['urls'] == ['https://example.org/case/1']
    assert not lookup(client,query='讲义.docx',category='statute')
    checked = check(client,dict(source=data['ref'],span_id='reading.test.2',quoted_text='原文链接。',claim='原文链接。'))
    assert checked['existence'] == 'verified' and checked['context'][1]['urls'] == result[1]['span']['urls']
