"""Build one native AgentScope context per speaking seat and validate its public submission."""

import json
from typing import Literal
from pydantic import Field
from agentscope.agent import Agent, InjectionConfig, ReActConfig
from agentscope.message import UserMsg
from contracts.models import Contract
from ..errors import ApiFailure
from ..runtime.records import RunContext
from ..runtime.config import RuntimeFailure
from .script import LINES


class Choice(Contract):
    material_index: int = Field(ge=0)
    focus: Literal["支持", "质疑", "待查"]
    issue: Literal["财物控制", "取得原因", "证据证明力", "行为经过", "主观认识", "因果联系"]


class Submission(Contract):
    quote: str = Field(min_length=1, max_length=300)
    argument: str = Field(min_length=1, max_length=600)


async def speech(request, user, id, d):
    stage, role = d["turns"][d["index"]]
    ids = list(d["materials"])
    index = d["index"] % len(ids)
    focus = {"judge": "待查", "prosecutor": "支持", "defender": "质疑", "witness": "待查"}[role]
    issue = "证据证明力" if stage == "investigation" else "取得原因" if stage == "debate" else "财物控制"
    if d["case"]["id"] not in ("C001", "C002", "C003"):
        issue = {"investigation": "证据证明力", "debate": "主观认识"}.get(stage, "行为经过")
    submission = None
    if d["engine"] == "agentscope":
        runtime = request.app.state.model_runtime
        if not runtime:
            raise ApiFailure("MODEL_UNAVAILABLE", 503, "模型尚未配置。")
        ctx = RunContext(owner_id=user, session_id=id, role=role)
        agent = Agent(
            name=role,
            system_prompt=d["cards"][role]["instructions"] + " 从公开材料列表选零起始编号和本轮论证方向。",
            model=runtime.agentscope_model(ctx),
            injection_config=InjectionConfig(inject_runtime_state=False),
            react_config=ReActConfig(max_iters=2),
        )
        prompt = dict(
            stage=stage,
            materials=list(d["materials"].items()),
            seat=d["cards"][role],
            seat_memory=d.get("memory", {}).get(role, []),
            public_history=d["history"],
        )
        try:
            reply = await agent.reply(
                UserMsg("court", json.dumps(prompt, ensure_ascii=False)), structured_schema=Choice
            )
            choice = Choice.model_validate(reply.structured_output)
            index, focus, issue = choice.material_index, choice.focus, choice.issue
            if index >= len(ids):
                raise ValueError()
            if role != "witness":
                # Fresh public-only context: no private card or planning messages can be echoed.
                speaker = Agent(
                    name=role,
                    system_prompt="你是教学庭审中的"
                    + role
                    + "。引用本轮公开材料的逐字原文，结合当前阶段、争点及已有公开发言提出本席意见。明确区分陈述、推论和未知，不新增事实或法条。",
                    model=runtime.agentscope_model(ctx),
                    injection_config=InjectionConfig(inject_runtime_state=False),
                    react_config=ReActConfig(max_iters=2),
                )
                public = dict(
                    stage=stage,
                    issue=issue,
                    focus=focus,
                    source=d["materials"][ids[index]],
                    history=d["history"],
                )
                turn = await speaker.reply(
                    UserMsg("court", json.dumps(public, ensure_ascii=False)), structured_schema=Submission
                )
                submission = Submission.model_validate(turn.structured_output)
                if submission.quote not in public["source"]:
                    raise ValueError()
        except (RuntimeFailure, ValueError, RuntimeError):
            raise ApiFailure("MODEL_UNAVAILABLE", 503, "模型未返回有效席位动作，可重试或切换本地。") from None
    mid = ids[index]
    line = LINES[stage][role]
    action = "speak"
    if stage == "investigation":
        action = {"prosecutor": "ask_witness", "defender": "present_material", "witness": "answer"}.get(
            role, "speak"
        )
        if role == "witness":
            line += " 材料原文记载：“" + d["materials"][mid][:160] + "”。"
    if action not in d["actions"][stage]:
        action = "speak"
    if stage == "debate" and role != "judge":
        line += " 请对照 " + mid + " 核查这一推论。"
    if submission:
        line += " 引文：“" + submission.quote + "”。本席意见：" + submission.argument
    return dict(text=line, material_id=mid, focus=focus, action=action, issue=issue)
