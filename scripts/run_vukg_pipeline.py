#!/usr/bin/env python3
"""Run the VUKG.L single-instrument research pipeline through Claude subagents."""
from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
from pathlib import Path

TICKER = "VUKG.L"
DATE = "2026-08-26"
RUN = Path("/Users/jarda/Documents/ATES/10-projects/trading-system/runs") / DATE / TICKER
ARTIFACTS = RUN / "artifacts"
REPO = Path("/Users/jarda/Repositories/trading-system")
SKILLS = REPO / ".agents" / "skills"

ROLE_FILES = {
    "market_analyst": "source-command-market-analyst/SKILL.md",
    "sentiment_analyst": "source-command-sentiment-analyst/SKILL.md",
    "news_analyst": "source-command-news-analyst/SKILL.md",
    "fundamentals_analyst": "source-command-fundamentals-analyst/SKILL.md",
    "bull_round_1": "source-command-bull-researcher/SKILL.md",
    "bear_round_1": "source-command-bear-researcher/SKILL.md",
    "bull_round_2": "source-command-bull-researcher/SKILL.md",
    "bear_round_2": "source-command-bear-researcher/SKILL.md",
    "research_manager": "source-command-research-manager/SKILL.md",
    "trader": "source-command-trader/SKILL.md",
    "risk_aggressive_round_1": "source-command-risk-aggressive/SKILL.md",
    "risk_conservative_round_1": "source-command-risk-conservative/SKILL.md",
    "risk_neutral_round_1": "source-command-risk-neutral/SKILL.md",
    "risk_aggressive_round_2": "source-command-risk-aggressive/SKILL.md",
    "risk_conservative_round_2": "source-command-risk-conservative/SKILL.md",
    "risk_neutral_round_2": "source-command-risk-neutral/SKILL.md",
    "portfolio_manager": "source-command-portfolio-manager/SKILL.md",
}
ORDER = list(ROLE_FILES)


def role_prompt(stage: str) -> str:
    return (SKILLS / ROLE_FILES[stage]).read_text() + "\n\n"


def call(stage: str, context: str, model: str = "sonnet") -> tuple[str, str]:
    prompt = (
        f"You are the subagent for pipeline stage {stage}.\n"
        f"The instrument is {TICKER}. The analysis date is {DATE}.\n"
        "This is research only. Never execute real or paper trades. Do not use em dashes.\n\n"
        + role_prompt(stage)
        + "\nRelevant pipeline context:\n"
        + context
        + "\nWrite only the requested non-empty report now."
    )
    p = subprocess.run(
        ["claude", "--bare", "-p", "--output-format", "json", "--no-session-persistence",
         "--model", model, "--tools=", prompt],
        cwd=REPO, text=True, capture_output=True, timeout=900, env=os.environ,
    )
    if p.returncode:
        raise RuntimeError(f"{stage}: claude exit {p.returncode}: {p.stderr[-3000:]}")
    try:
        payload = json.loads(p.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{stage}: invalid Claude JSON: {p.stdout[-3000:]}") from exc
    response = str(payload.get("result", "")).strip()
    agent_id = str(payload.get("session_id", "")).strip()
    if not response:
        raise RuntimeError(f"{stage}: empty subagent response")
    if not agent_id:
        raise RuntimeError(f"{stage}: missing subagent identifier")
    return response, agent_id


def write_artifact(stage: str, response: str, agent_id: str) -> None:
    extra = ""
    if stage == "portfolio_manager":
        extra = (
            "pipeline_status: complete\nagent_stage_count: 17\n"
            "bull_bear_rounds: 2\nrisk_debate_rounds: 2\n"
            f"run_manifest: {RUN / 'run_manifest.json'}\n"
        )
    front = ("---\n" f"ticker: {TICKER}\n" f"analysis_date: {DATE}\n"
             f"stage: {stage}\nstatus: completed\nagent_id: {agent_id}\n" + extra + "---\n\n")
    (ARTIFACTS / f"{stage}.md").write_text(front + response + "\n")


def bundle(stages: list[str]) -> str:
    return "\n\n".join(
        f"===== {s} =====\n{(ARTIFACTS / (s + '.md')).read_text()}" for s in stages
    )


def run() -> None:
    env_file = REPO / ".env"
    if env_file.exists():
        for raw in env_file.read_text().splitlines():
            if raw.strip() and not raw.lstrip().startswith("#") and "=" in raw:
                key, value = raw.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    data = {
        "market_analyst": Path("/tmp/vukg_market.txt").read_text(),
        "sentiment_analyst": Path("/tmp/vukg_sentiment.txt").read_text(),
        "news_analyst": Path("/tmp/vukg_news.txt").read_text(),
        "fundamentals_analyst": Path("/tmp/vukg_fundamentals.txt").read_text(),
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(call, s, data[s]): s for s in data}
        for future in concurrent.futures.as_completed(futures):
            stage = futures[future]
            response, agent_id = future.result()
            write_artifact(stage, response, agent_id)
            print(f"completed {stage} {agent_id}", flush=True)

    analysts = bundle(["market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst"])
    debate = []
    for stage in ["bull_round_1", "bear_round_1", "bull_round_2", "bear_round_2"]:
        context = analysts + "\n\n===== DEBATE SO FAR =====\n" + "\n\n".join(debate)
        response, agent_id = call(stage, context, "sonnet")
        write_artifact(stage, response, agent_id)
        debate.append(f"===== {stage} =====\n{response}")
        print(f"completed {stage} {agent_id}", flush=True)

    context = "===== FULL BULL/BEAR DEBATE =====\n" + "\n\n".join(debate)
    response, agent_id = call("research_manager", context, "opus")
    write_artifact("research_manager", response, agent_id)
    print(f"completed research_manager {agent_id}", flush=True)

    response, agent_id = call("trader", bundle(["research_manager"]), "sonnet")
    write_artifact("trader", response, agent_id)
    print(f"completed trader {agent_id}", flush=True)

    risk = []
    base = bundle(["market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst", "trader"])
    for stage in ["risk_aggressive_round_1", "risk_conservative_round_1", "risk_neutral_round_1",
                  "risk_aggressive_round_2", "risk_conservative_round_2", "risk_neutral_round_2"]:
        context = base + "\n\n===== RISK DEBATE SO FAR =====\n" + "\n\n".join(risk)
        response, agent_id = call(stage, context, "sonnet")
        write_artifact(stage, response, agent_id)
        risk.append(f"===== {stage} =====\n{response}")
        print(f"completed {stage} {agent_id}", flush=True)

    final_context = (bundle(["research_manager", "trader"]) +
                     "\n\n===== FULL RISK DEBATE =====\n" + "\n\n".join(risk))
    response, agent_id = call("portfolio_manager", final_context, "opus")
    write_artifact("portfolio_manager", response, agent_id)
    print(f"completed portfolio_manager {agent_id}", flush=True)

    records = []
    for stage in ORDER:
        meta = {"stage": stage, "agent_id": ""}
        for line in (ARTIFACTS / f"{stage}.md").read_text().splitlines():
            if line.startswith("agent_id:"):
                meta["agent_id"] = line.split(":", 1)[1].strip()
        records.append({"stage": stage, "artifact": f"artifacts/{stage}.md",
                        "status": "completed", "agent_id": meta["agent_id"]})
    manifest = {"schema_version": 1, "ticker": TICKER, "analysis_date": DATE,
                "status": "completed", "agent_stage_count": 17, "stages": records}
    (RUN / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"manifest {RUN / 'run_manifest.json'}", flush=True)


if __name__ == "__main__":
    run()
