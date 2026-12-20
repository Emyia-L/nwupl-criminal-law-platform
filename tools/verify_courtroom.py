"""Run the synthetic C001 courtroom against the current API."""

import argparse
import json
from datetime import datetime, timezone
from uuid import uuid4
import httpx
from tools.verify_account import verification_headers
from apps.api.app.settings import ROOT, Settings


def run(live):
    settings = Settings()
    report = dict(
        checked_at=datetime.now(timezone.utc).isoformat(),
        template="C001.trial:v1",
        mode="observe",
        model=settings.llm_model if live else None,
        provider_error=None,
    )
    with httpx.Client(
        base_url=f"http://127.0.0.1:{settings.api_port}/api/v1/",
        headers=verification_headers('teacher'),
        timeout=180,
        trust_env=False,
    ) as c:

        def post(path, body):
            return c.post(path, json=body, headers={"Idempotency-Key": uuid4().hex})

        pack = (
            post(
                "trial-packages",
                dict(
                    case=dict(id="C001", version=1),
                    template=dict(id="C001.trial", version=1),
                    selected_material_ids=["C001.M1", "C001.M2", "C001.M3", "C001.M4"],
                    reviewed_script=True,
                ),
            )
            .raise_for_status()
            .json()
        )
        response = post(
            "trials", dict(package=pack["package"], mode="observe", engine="agentscope" if live else "local")
        )
        path = "trials/" + response.raise_for_status().json()["session_id"]
        for i in range(16):
            v = c.get(path).raise_for_status().json()
            if v["status"] == "completed":
                break
            r = post(path + "/commands", dict(operation="step", expected_revision=v["revision"]))
            if live and r.status_code == 503 and not report["provider_error"]:
                report["provider_error"] = r.json()["code"]
                post(
                    path + "/commands", dict(operation="local", expected_revision=v["revision"])
                ).raise_for_status()
            else:
                r.raise_for_status()
        report.update(
            turns=len(v["history"]),
            seats=sorted({h["role"] for h in v["history"]}),
            completed=v["status"] == "completed",
            final_engine=v["engine"],
            trial=v["session"]["session_id"],
        )
    target = ROOT / "docs/validation" / ("M5-live.json" if live else "M5-http.json")
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(json.dumps(report))
    return report["completed"] and not report["provider_error"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    raise SystemExit(0 if run(parser.parse_args().live) else 1)
