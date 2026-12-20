"""Real framework execution; offline uses explicit scripted models, --live calls provider."""
import argparse
import asyncio
import importlib.metadata
import json
import os
import platform
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from pydantic import BaseModel, Field
from agentscope.agent import Agent, InjectionConfig, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.formatter import OpenAIChatFormatter
from agentscope.message import TextBlock, ToolCallBlock, ToolResultState, UserMsg
from agentscope.model import ChatModelBase, ChatResponse, OpenAIChatModel
from agentscope.permission import PermissionBehavior, PermissionDecision
from agentscope.state import AgentState
from agentscope.tool import FunctionTool, Toolkit, ToolChunk
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from langgraph.checkpoint.sqlite import SqliteSaver

ROOT = Path(__file__).resolve().parents[1]


class Probe(BaseModel):
    material_id: str = Field(description="材料编号，固定M1")
    summary: str = Field(description="中文材料摘要")


class ScriptedModel(ChatModelBase):
    """Deterministic adapter: validates framework mechanics, never model intelligence."""
    def __init__(self, replies):
        super().__init__(credential=OpenAICredential(api_key="offline-not-a-real-key"),
            model="scripted-offline", parameters=self.Parameters(), stream=False, max_retries=0)
        self.replies = list(replies)
        self.received = []
        self.formatter = OpenAIChatFormatter()

    async def _call_api(self, model_name, messages, tools=None, tool_choice=None, **kwargs):
        self.received.append(json.dumps([m.model_dump(mode="json") for m in messages],ensure_ascii=False))
        if not self.replies:
            raise RuntimeError("Scripted model exhausted")
        return ChatResponse(content=self.replies.pop(0),is_last=True)


class State(TypedDict, total=False):
    facts: str
    answer: str
    result: dict


def graph_nodes(live=False, base_url=None):
    def ask(state):
        answer = interrupt({"question_id":"Q1", "question":"手机如何取得？可以回答暂时无法补充。"})
        return {"answer":answer}

    def analyze(state):
        if live:
            from langchain_openai import ChatOpenAI
            model = ChatOpenAI(model=os.environ["LLM_MODEL"],base_url=base_url,
                api_key=os.environ["LLM_API_KEY"],timeout=40,max_retries=0)
            result = model.with_structured_output(Probe,method="function_calling").invoke(
                "仅测试接口。M1：合成手机材料。用户补充："+state["answer"]+"。返回材料编号M1和中文摘要，不作法律判断。")
            return {"result":result.model_dump()}
        return {"result":{"material_id":"M1","summary":"中文补充："+state["answer"]}}
    return ask, analyze


def compile_graph(saver, live=False, base_url=None):
    ask, analyze = graph_nodes(live,base_url)
    g=StateGraph(State)
    g.add_node("ask",ask);g.add_node("analyze",analyze)
    g.add_edge(START,"ask");g.add_edge("ask","analyze");g.add_edge("analyze",END)
    return g.compile(checkpointer=saver)


def graph_probe(path, live=False, base_url=None):
    config={"configurable":{"thread_id":"probe-live" if live else "probe-offline"}}
    with SqliteSaver.from_conn_string(str(path)) as saver:
        g=compile_graph(saver,live,base_url)
        first=g.invoke({"facts":"合成手机材料"},config)
        assert "__interrupt__" in first
    # Recreate both saver and graph to prove persisted resume rather than same-object continuation.
    with SqliteSaver.from_conn_string(str(path)) as saver:
        g=compile_graph(saver,live,base_url)
        result=g.invoke(Command(resume="未获得同意，具体目的待核实"),config)
        validated=Probe.model_validate(result["result"])
        assert validated.material_id=="M1" and validated.summary
        return {"interrupt":True,"fresh_graph_resume":True,"structured_output":True}


async def agent_probe(path, live=False, base_url=None):
    called=[]
    async def lookup_material(material_id: str) -> ToolChunk:
        """Read a public synthetic material by its material_id; only M1 exists."""
        if material_id != "M1":
            raise ValueError("UNKNOWN_REFERENCE")
        called.append(material_id)
        return ToolChunk(content=[TextBlock(text="M1：合成手机材料，取得方式待核实。")],state=ToolResultState.SUCCESS)

    tk=Toolkit()
    await tk.add_tool(FunctionTool(lookup_material,is_read_only=True,
        permission=PermissionDecision(behavior=PermissionBehavior.ALLOW,message="Allow fixed public synthetic lookup")))
    if live:
        def model():
            return OpenAIChatModel(credential=OpenAICredential(api_key=os.environ["LLM_API_KEY"],base_url=base_url),
                model=os.environ["LLM_MODEL"],stream=False,max_retries=0,client_kwargs={"timeout":40.0})
        first_model,second_model=model(),model()
    else:
        first_model=ScriptedModel([
            [ToolCallBlock(id="lookup-1",name="lookup_material",input='{"material_id":"M1"}')],
            [TextBlock(text="控方：M1材料的取得方式仍需核实。")]])
        second_model=ScriptedModel([[TextBlock(text="辩方：不能由手机结果补造主观目的。")]])
    kwargs={"injection_config":InjectionConfig(inject_runtime_state=False),"react_config":ReActConfig(max_iters=4)}
    prosecutor=Agent(name="prosecutor",system_prompt="你是中文教学角色。必须先调用lookup_material读取M1，再用一句中文说明材料范围；不作案件裁判。",model=first_model,toolkit=tk,**kwargs)
    # Marker verifies that the peer is not automatically given private memory.
    await prosecutor.observe(UserMsg("private","PROSECUTOR_ONLY_SENTINEL"))
    result=await prosecutor.reply(UserMsg("student","请读取M1并作一句回应。"))
    assert called and set(called)=={"M1"},f"MATERIAL_TOOL_NOT_EXECUTED:count={len(called)}"
    serialized=prosecutor.state.model_dump_json()
    path.write_text(serialized,encoding="utf-8")
    restore_model=first_model if live else ScriptedModel([[TextBlock(text="恢复后继续：M1仍需要核实。")]])
    restored=Agent(name="prosecutor",system_prompt="你是控方角色。只说明M1公开材料，不复述私有信息。",model=restore_model,
        state=AgentState.model_validate_json(path.read_text(encoding="utf-8")),**kwargs)
    assert restored.state.model_dump(mode="json")==prosecutor.state.model_dump(mode="json"),"STATE_ROUNDTRIP_MISMATCH"
    defender=Agent(name="defender",system_prompt="你是中文辩方教学角色。仅凭收到的公开材料，一句话回应，不补造事实。",model=second_model,**kwargs)
    # Controller passes ONLY public accepted speech; no shared-memory broadcast.
    public_text="\n".join(b.text for b in result.content if isinstance(b,TextBlock))
    assert public_text and "PROSECUTOR_ONLY_SENTINEL" not in public_text,"PRIVATE_MARKER_PUBLIC_OUTPUT_OR_EMPTY"
    peer=await defender.reply(UserMsg("public_speech",public_text))
    assert peer.content,"PEER_REPLY_EMPTY"
    assert "PROSECUTOR_ONLY_SENTINEL" not in defender.state.model_dump_json(),"PRIVATE_MARKER_FORWARDED"
    if live:
        continued=await restored.reply(UserMsg("student","根据此前材料M1，返回material_id为M1及中文summary。"),structured_schema=Probe)
        structured=Probe.model_validate(continued.structured_output)
        assert structured.material_id=="M1" and structured.summary,"AGENT_STRUCTURED_INVALID"
    else:
        continued=await restored.reply(UserMsg("student","恢复后继续说明M1。"))
        assert continued.content,"RESTORED_REPLY_EMPTY"
    if not live:
        assert all("PROSECUTOR_ONLY_SENTINEL" not in m for m in second_model.received)
    return {"two_roles":True,"tool_executed":True,"agent_state_roundtrip":True,
        "private_marker_not_forwarded":True,"public_text_present":True,
        "restored_agent_continues":True,"structured_output":"passed" if live else "not_exercised_offline",
        "public_tool_read_count":len(called)}


def run(live=False):
    report={"executed_at":datetime.now(timezone.utc).isoformat(),"python":platform.python_version(),
        "mode":"live" if live else "offline_scripted",
        "versions":{n:importlib.metadata.version(n) for n in ["agentscope","langgraph","langgraph-checkpoint-sqlite","langchain-openai","pydantic"]}}
    base=None
    if live:
        required=[k for k in ["LLM_API_KEY","LLM_BASE_URL","LLM_MODEL"] if not os.environ.get(k)]
        if required:
            report.update(status="blocked",missing_env=required)
            return report
        base=os.environ["LLM_BASE_URL"].rstrip("/")
        if not base.endswith("/v1"):
            base+="/v1"
        report.update(base_url=base,model=os.environ["LLM_MODEL"])
    with tempfile.TemporaryDirectory(prefix="criminal-law-probe-") as tmp:
        try:
            report["langgraph"]=graph_probe(Path(tmp)/"graph.sqlite",live,base)
            report["agentscope"]=asyncio.run(asyncio.wait_for(agent_probe(Path(tmp)/"agent.json",live,base),timeout=160))
            report["status"]="passed"
        except Exception as exc:
            # Keep provider payloads, auth headers and credential strings out of artifacts.
            report.update(status="failed",error_type=type(exc).__name__)
            if isinstance(exc,AssertionError):report["check"]=str(exc)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--live",action="store_true")
    args=parser.parse_args(); report=run(args.live)
    output=ROOT/"docs/validation"/("T003-live.json" if args.live else "T003-offline.json")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report["status"]=="passed" else 2)
