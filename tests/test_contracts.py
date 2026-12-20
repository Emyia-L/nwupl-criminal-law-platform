import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import pytest
from pydantic import ValidationError
from contracts.models import *
from contracts.policy import Viewer, can_read, guard_student_action, can_commit_generation

ROOT=Path(__file__).resolve().parents[1]


def ref(id):return VersionRef(id=id,version=1)


def trial(**overrides):
    data=dict(id=uuid4(),owner_id="student-1",package=ref("C001.trial"),
        manifest=Manifest(case=ref("C001"),sources=[ref("CL264")],prompt=ref("trial"),model="test"),
        mode="student_defender",status="waiting_input",stage="debate",speaker="defender",
        student_role="defender",revision=3,generation=2)
    data.update(overrides)
    return TrialSession(**data)


@pytest.mark.parametrize('scope,role',[('public','judge'),('teacher_private','defender'),('role_private',None)])
def test_visibility_rejects_ambiguous_audience(scope,role):
    with pytest.raises(ValidationError):Visibility(scope=scope,role=role)


@pytest.mark.parametrize('visibility,viewer,expected',[
    (Visibility(scope='public'),Viewer(False),False),
    (Visibility(scope='public'),Viewer(True),True),
    (Visibility(scope='teacher_private'),Viewer(True,Role.JUDGE),False),
    (Visibility(scope='teacher_private'),Viewer(True,teacher=True),True),
    (Visibility(scope='teacher_private'),Viewer(True,evaluator=True),True),
    (Visibility(scope='role_private',role='prosecutor'),Viewer(True,Role.DEFENDER),False),
    (Visibility(scope='role_private',role='prosecutor'),Viewer(True,Role.PROSECUTOR),True),
    (Visibility(scope='role_private',role='prosecutor'),Viewer(True,teacher=True),False),
])
def test_material_audience_matrix(visibility,viewer,expected):
    assert can_read(visibility,viewer) is expected


def test_students_cannot_impersonate_role_or_commit_stale_input():
    state=trial()
    okay=AgentAction(role='defender',action='speak',text='我认为仍需核实主观目的。')
    guard_student_action(state,okay,3,2)
    for revision,generation in [(2,2),(3,1)]:
        with pytest.raises(ValueError,match='VERSION_CONFLICT'):guard_student_action(state,okay,revision,generation)
    with pytest.raises(ValueError,match='FORBIDDEN'):
        guard_student_action(state,AgentAction(role='prosecutor',action='speak',text='冒用席位'),3,2)
    with pytest.raises(ValueError,match='INVALID_STATE'):
        guard_student_action(trial(status='paused'),okay,3,2)


@pytest.mark.parametrize('status',['paused','cancelled','completed','failed'])
def test_late_generation_cannot_commit(status):
    extra={'stage':'finished','speaker':None} if status=='completed' else {}
    assert not can_commit_generation(trial(status=status,**extra),2)
    assert not can_commit_generation(trial(status='running'),1)
    assert can_commit_generation(trial(status='running'),2)


def test_waiting_and_completed_states_require_consistency():
    with pytest.raises(ValidationError):trial(mode='observe',student_role=None)
    with pytest.raises(ValidationError):trial(speaker='prosecutor')
    with pytest.raises(ValidationError):trial(status='completed')
    with pytest.raises(ValidationError):
        AnalysisSession(id=uuid4(),owner_id='student-1',manifest=trial().manifest,status='waiting_input',revision=0)


def test_unknown_transport_fields_and_empty_answers_are_rejected():
    with pytest.raises(ValidationError):TrialStart(package=ref('p'),mode='observe',teacher=True)
    with pytest.raises(ValidationError):AnalysisInput(expected_revision=0,answers={})
    with pytest.raises(ValidationError):AnalysisInput(expected_revision=0,answers={'Q1':'是'},cannot_answer=['Q1'])
    with pytest.raises(ValidationError):AgentAction(role='judge',action='present_material',text='展示')


def test_public_case_rejects_private_material():
    with pytest.raises(ValidationError):
        TeachingCase(ref=ref('C001'),title='test',origin='synthetic',background='合成',crime_ids=[],facts=[],
            materials=[Material(id='M1',title='teacher',text='答案',origin='synthetic',visibility=Visibility(scope='teacher_private'))])


def test_publishing_requires_attribution_and_unobserved_is_not_zero():
    with pytest.raises(ValidationError):Review(status='published')
    Review(status='published',reviewer_id='teacher-1',reviewed_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):ScoreItem(criterion_id='facts',level=0,observed=False,event_ids=[],reason='未观察',improvement='待练习')
    with pytest.raises(ValidationError):ScoreItem(criterion_id='facts',level=4,observed=True,event_ids=[],reason='无证据',improvement='补证据')


def test_seed_packs_have_no_dangling_references_and_stay_unpublished():
    root=ROOT/'content/seed'
    sources=[LegalSource.model_validate_json(p.read_text(encoding='utf-8')) for p in (root/'sources').glob('*.json')]
    spans={s.id for source in sources for s in source.spans}
    source_refs={(s.ref.id,s.ref.version) for s in sources}
    for folder in sorted((root/'cases').glob('C*')):
        case=TeachingCase.model_validate_json((folder/'public.json').read_text(encoding='utf-8'))
        guide=TeacherGuide.model_validate_json((folder/'teacher_private.json').read_text(encoding='utf-8'))
        package=TrialPackage.model_validate_json((folder/'trial_package.json').read_text(encoding='utf-8'))
        assert case.ref==guide.case==package.case
        assert case.review.status==guide.review.status==package.review.status=='pending_review'
        assert set(package.public_material_ids)=={m.id for m in case.materials}
        assert {(r.id,r.version) for r in package.source_refs} <= source_refs
        assert all(c.span_id in spans for c in guide.citations)
        for role in Role:
            card=RoleCard.model_validate_json((folder/'roles'/f'{role}.json').read_text(encoding='utf-8'))
            assert card.role==role and card.case==case.ref
            assert package.role_card_refs[role].id==case.ref.id+'.'+role
        assert package.rubric.id=='RUBRIC.core'
    for role in ['prosecutor','defender']:
        rubric=Rubric.model_validate_json((root/'rubrics'/f'{role}.json').read_text(encoding='utf-8'))
        assert rubric.review.status=='pending_review'
    assert json.loads((root/'manifest.json').read_text(encoding='utf-8'))['publication_allowed'] is False


def test_openapi_valid_and_public_responses_do_not_reference_teacher_dtos():
    from openapi_spec_validator import validate
    spec=json.loads((ROOT/'contracts/generated/openapi.json').read_text(encoding='utf-8'))
    validate(spec)
    components=spec['components']['schemas']
    def refs(node,seen=None):
        seen=set() if seen is None else seen
        if isinstance(node,dict):
            refname=node.get('$ref','').split('/')[-1]
            if refname in components and refname not in seen:
                seen.add(refname);refs(components[refname],seen)
            for value in node.values():refs(value,seen)
        elif isinstance(node,list):
            for item in node:refs(item,seen)
        return seen
    for path,operations in spec['paths'].items():
        for operation in operations.values():
            if operation.get('x-required-permission')!='teacher':
                reachable=refs(operation['responses'])
                assert not reachable & {'TeacherGuide','RoleCard','Rubric','ContentDetail'},path
                assert 'requestBody' not in operation or 'owner_id' not in json.dumps(operation['requestBody'])
