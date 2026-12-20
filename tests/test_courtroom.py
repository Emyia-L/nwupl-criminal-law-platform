from uuid import uuid4
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from apps.api.app.settings import ROOT
from apps.api.app.storage.seed import import_bundle, load_bundle
from apps.api.app.storage.models import RoleSnapshotRecord, TrialCheckpointRecord

T = {'Cookie':'law_session=fixture-teacher-1'}
BASE = "/api/v1"


def post(c, path, body, key=None):
    return c.post(BASE + path, json=body, headers={**T, "Idempotency-Key": key or uuid4().hex})


@pytest.fixture
def court(api_client):
    c, conn, _, _ = api_client
    with Session(conn) as db, db.begin():
        import_bundle(db, load_bundle(ROOT / "content/seed"))
    return c, conn


@pytest.mark.parametrize("mode", ["observe", "student_prosecutor", "student_defender"])
def test_script_all_seats(court, mode):
    c, conn = court
    body = dict(
        mode=mode,
        package=dict(id="C001.trial", version=1),
        reviewed_script=True,
        selected_material_ids=["C001.M1"],
    )
    first = post(c, "/trials", body)
    assert first.status_code == 202, first.text
    path = "/trials/" + first.json()["session_id"]

    def read():
        return c.get(BASE + path, headers=T).json()

    assert c.get(BASE + path, headers={'Cookie':'law_session=fixture-student-1'}).status_code == 404
    v = read()
    assert list(v["materials"]) == ["C001.M1"]
    assert (v["seat"] is None) == (mode == "observe")
    for i in range(14):
        v = read()
        if i == 0:
            assert (
                post(
                    c, path + "/commands", dict(expected_revision=v["revision"], operation="pause")
                ).status_code
                == 202
            )
            paused = read()
            assert paused["status"] == "paused" and paused["turn"] == v["turn"]
            assert (
                post(
                    c, path + "/commands", dict(expected_revision=paused["revision"], operation="step")
                ).status_code
                == 409
            )
            assert (
                post(
                    c, path + "/commands", dict(expected_revision=paused["revision"], operation="continue")
                ).status_code
                == 202
            )
            v = read()
        body = dict(expected_revision=v["revision"], operation="step")
        if v["status"] == "waiting_input":
            assert post(c, path + "/commands", body).status_code == 409
            body.update(operation="speak", role=v["role"], text="请核实材料来源。", material_id="C001.M1")
            assert (
                post(c, path + "/commands", {**body, "material_id": "C001.witness.note"}).status_code == 422
            )
        key = uuid4().hex
        reply = post(c, path + "/commands", body, key)
        assert reply.status_code == 202, reply.text
        assert post(c, path + "/commands", body, key).json() == reply.json()
    v = read()
    assert v["status"] == "completed" and len(v["history"]) == 14
    assert len({h["role"] for h in v["history"]}) == 4 and not v["turn"]
    assert "role_private" not in str(v["history"])
    with Session(conn) as db:
        assert db.scalar(select(func.count()).select_from(TrialCheckpointRecord)) == 14
        assert db.scalar(select(func.count()).select_from(RoleSnapshotRecord)) == 56


def test_selected_analysis_frozen(court):
    c, _ = court
    case = dict(id="C001", version=1)
    a = post(c, "/analyses", dict(case=case, engine="local", mode="direct")).json()["session_id"]
    v = c.get(BASE + "/analyses/" + a, headers=T).json()
    post(
        c,
        "/analyses/" + a + "/inputs",
        dict(expected_revision=v["session"]["revision"], answers={"confirm": "已核对"}),
    )
    r = c.get(BASE + "/analyses/" + a, headers=T).json()["result"]
    id = r["facts"][0]["id"]
    body = dict(
        mode="observe",
        package=dict(id="C001.trial", version=1),
        analysis_revision=r["ref"],
        fact_ids=[id],
        selected_material_ids=["C001.M1"],
    )
    assert post(c, "/trials", body).status_code == 422
    started = post(c, "/trials", {**body, "reviewed_script": True})
    assert started.status_code == 202, started.text
    v = c.get(BASE + "/trials/" + started.json()["session_id"], headers=T).json()
    assert set(v["materials"]) == {"C001.M1", "analysis." + id} and v["analysis_revision"] == r["ref"]
    assert "candidates" not in v and "counterarguments" not in v


def test_private_choice_and_public_reply_native_agents(court, api_client):
    import json, httpx
    from apps.api.app.runtime.models import ModelRuntime
    from apps.api.app.runtime.config import ModelConfig
    from apps.api.app.runtime.records import RunRecorder, MemoryRunStore

    calls = []

    def respond(req):
        body = json.loads(req.content)
        fn = body["tools"][0]["function"]
        plan = "material_index" in str(fn["parameters"])
        calls.append((plan, json.dumps(body["messages"], ensure_ascii=False)))
        args = (
            dict(material_index=0, focus="待查", issue="证据证明力")
            if plan
            else dict(quote="李某将手机放在桌上", argument="请双方核对原文。")
        )
        message = dict(
            role="assistant",
            content=None,
            tool_calls=[
                dict(
                    id=uuid4().hex,
                    type="function",
                    function=dict(name=fn["name"], arguments=json.dumps(args)),
                )
            ],
        )
        return httpx.Response(
            200,
            json=dict(
                id="fixture",
                object="chat.completion",
                created=1,
                model="fixture",
                choices=[dict(index=0, message=message, finish_reason="tool_calls")],
                usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            ),
        )

    c, _ = court
    app = api_client[2]
    app.state.model_runtime = ModelRuntime(
        ModelConfig(api_key="fixture", base_url="https://mock.invalid/v1", model="fixture"),
        RunRecorder(MemoryRunStore()),
        transport=httpx.MockTransport(respond),
    )
    path = (
        "/trials/"
        + post(
            c,
            "/trials",
            dict(
                mode="observe",
                package=dict(id="C001.trial", version=1),
                reviewed_script=True,
                engine="agentscope",
            ),
        ).json()["session_id"]
    )
    for i in range(14):
        v = c.get(BASE + path, headers=T).json()
        result = post(c, path + "/commands", dict(expected_revision=v["revision"], operation="step"))
        assert result.status_code == 202, result.text
    assert c.get(BASE + path, headers=T).json()["status"] == "completed"
    assert len([p for p, _ in calls if p]) == 14
    for private, context in calls:
        if private:
            assert (
                sum(
                    "." + role + ".note" in context for role in ("judge", "prosecutor", "defender", "witness")
                )
                == 1
            )
        else:
            assert ".note" not in context
