"""Verify the running content matrix and exercise the full feedback loop with synthetic statements."""

import argparse, json
from datetime import datetime, timezone
from uuid import uuid4
from io import BytesIO
import httpx
from tools.verify_account import verification_headers
from docx import Document
from apps.api.app.settings import ROOT, Settings


def run(live):
    result = dict(timestamp=datetime.now(timezone.utc).isoformat(), checks={})
    checks = result["checks"]
    with httpx.Client(
        base_url=f"http://127.0.0.1:{Settings().api_port}/api/v1/",
        headers=verification_headers('teacher'),
        trust_env=False,
        timeout=180,
    ) as c:

        def get(path):
            return c.get(path).raise_for_status().json()

        def command(path, **body):
            return c.post(path, json=body, headers={"Idempotency-Key": uuid4().hex})

        pack = get("study-editions/2/review")
        course = pack["pack"]
        cases = get("analysis-cases")
        templates = get("court-packages")
        result["matrix"] = dict(
            crimes=len(course["lessons"]),
            comparisons=len(course["comparisons"]),
            exercises=sum(len(l["exercises"]) for l in course["lessons"]),
            cases=len({x["ref"]["id"] for x in cases}),
            court_cases=len({x["case"]["id"] for x in templates}),
        )
        checks["matrix"] = list(result["matrix"].values()) == [24, 8, 72, 36, 8]
        result["review_status"] = pack["review"]["status"]
        case = dict(id="C004", version=1)
        analysis = (
            "analyses/"
            + command("analyses", case=case, mode="direct", engine="local")
            .raise_for_status()
            .json()["session_id"]
        )
        from time import monotonic, sleep

        def snapshot():
            end = monotonic() + 60
            while monotonic() < end:
                v = get(analysis)
                if v["session"]["status"] != "running":
                    return v
                sleep(0.3)
            raise TimeoutError("analysis step")

        v = snapshot()
        command(
            analysis + "/inputs", expected_revision=v["session"]["revision"], answers={"confirm": "已核对"}
        ).raise_for_status()
        v = snapshot()
        r = v["result"]
        checks["expanded_analysis"] = r["candidates"][0]["crime_id"] == "CR03"
        prepared = (
            command(
                "trial-packages",
                case=case,
                template=dict(id="C004.trial", version=1),
                analysis_revision=r["ref"],
                selected_material_ids=["C004.M1"],
                fact_ids=[r["facts"][0]["id"]],
                reviewed_script=True,
            )
            .raise_for_status()
            .json()
        )
        path = (
            "trials/"
            + command("trials", package=prepared["package"], mode="student_defender")
            .raise_for_status()
            .json()["session_id"]
        )
        for _ in range(15):
            t = get(path)
            if t["status"] == "completed":
                break
            body = dict(expected_revision=t["revision"], operation="step")
            if t["status"] == "waiting_input":
                body.update(
                    operation="speak",
                    role="defender",
                    text="因为录像只记载交包时点，其他解释仍需核实。请对照材料。",
                    material_id="C004.M1",
                )
            command(path + "/commands", **body).raise_for_status()
        checks["training_completed"] = t["status"] == "completed"
        if live:
            resp = command(path + "/evaluate?model=true")
            result["model"] = Settings().llm_model
            result["model_status"] = resp.status_code
            checks["provider_assessment"] = resp.is_success and resp.json()["engine"] == "模型初评"
            if not resp.is_success:
                result["model_error"] = resp.json().get("code")
        a = command(path + "/evaluate").raise_for_status().json()
        v = get(path + "/review")
        students = {e["id"] for e in v["events"] if e["student"]}
        checks["evidence"] = bool(students) and all(set(item["event_ids"]) <= students for item in a["items"])
        checks["revisit"] = bool(v["recommendations"])
        for kind, session in [("analysis", analysis), ("trial", path), ("review", path)]:
            e = (
                command("exports", session_id=session.split("/")[1], kind=kind, format="docx")
                .raise_for_status()
                .json()
            )
            data = c.get(e["download_url"].removeprefix("/api/v1/")).raise_for_status().content
            checks[kind + "_docx"] = len(Document(BytesIO(data)).paragraphs) > 10
        result["trial_id"] = path.split("/")[1]
    result["passed"] = all(checks.values())
    target = ROOT / "docs/validation" / ("M6-M7-live.json" if live else "M6-M7-demo.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8")
    print(json.dumps(result))
    return result["passed"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    raise SystemExit(0 if run(p.parse_args().live) else 1)
