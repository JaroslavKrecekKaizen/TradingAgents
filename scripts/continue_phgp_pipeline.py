from pathlib import Path
import json
from run_vfeg_pipeline import TICKER, DATE, RUN, ARTIFACTS, ORDER, call, write_artifact, bundle

def main():
    risk_stages = ["risk_aggressive_round_1", "risk_conservative_round_1", "risk_neutral_round_1", "risk_aggressive_round_2", "risk_conservative_round_2", "risk_neutral_round_2"]
    base = bundle(["market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst", "trader"])
    risk = []
    for stage in risk_stages[:-1]:
        risk.append(f"===== {stage} =====\n" + (ARTIFACTS / (stage + ".md")).read_text())
    stage = "risk_neutral_round_2"
    response, agent_id = call(stage, base + "\n\n===== RISK DEBATE SO FAR =====\n" + "\n\n".join(risk), "opus")
    write_artifact(stage, response, agent_id)
    print(f"completed {stage} {agent_id}", flush=True)
    risk.append(f"===== {stage} =====\n{response}")
    final = bundle(["research_manager", "trader"]) + "\n\n===== FULL RISK DEBATE =====\n" + "\n\n".join(risk)
    stage = "portfolio_manager"
    response, agent_id = call(stage, final, "opus")
    write_artifact(stage, response, agent_id)
    print(f"completed {stage} {agent_id}", flush=True)
    records = []
    for stage in ORDER:
        lines = (ARTIFACTS / f"{stage}.md").read_text().splitlines()
        aid = next(line.split(":", 1)[1].strip() for line in lines if line.startswith("agent_id:"))
        records.append({"stage": stage, "artifact": f"artifacts/{stage}.md", "status": "completed", "agent_id": aid})
    manifest = {"schema_version": 1, "ticker": TICKER, "analysis_date": DATE, "status": "completed", "agent_stage_count": 17, "stages": records}
    (RUN / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"manifest {RUN / 'run_manifest.json'}", flush=True)

if __name__ == "__main__":
    main()
