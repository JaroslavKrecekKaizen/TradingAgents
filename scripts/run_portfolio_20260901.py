#!/usr/bin/env python3
from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
from pathlib import Path

DATE = "2026-09-01"
REPO = Path("/Users/jarda/Repositories/trading-system")
VAULT = Path(os.environ.get("TRADING_VAULT", "/Users/jarda/TradingVault"))
RUNS = VAULT / "runs" / DATE
DECISIONS = VAULT / "decisions"
SKILLS = REPO / ".agents" / "skills"

INPUTS = [
    "VUKG.L", "VWRP.L", "VFEG.L", "VJPB.L", "GB00B41XG308",
    "SGLP.L", "PHGP.L", "GB00B0CNH163", "LU1033663649",
    "GB0031919235", "IE00B5339C57", "GB00BF0TZG22", "GB00BHZK8D21",
    "DFNG.L", "WDEP.L", "WREE.L", "URNG.L",
]
STAGES = [
    "market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst",
    "bull_round_1", "bear_round_1", "bull_round_2", "bear_round_2",
    "research_manager", "trader", "risk_aggressive_round_1",
    "risk_conservative_round_1", "risk_neutral_round_1", "risk_aggressive_round_2",
    "risk_conservative_round_2", "risk_neutral_round_2", "portfolio_manager",
]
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


def load_env() -> None:
    env_file = REPO / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        if raw.strip() and not raw.lstrip().startswith("#") and "=" in raw:
            key, value = raw.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def canonical(raw: str) -> str:
    code = "from tradingagents.dataflows.symbol_utils import normalize_symbol, is_isin; print(normalize_symbol(%r) if is_isin(%r) else %r)" % (raw, raw, raw)
    result = subprocess.run([str(REPO / ".venv/bin/python"), "-c", code], cwd=REPO,
                            text=True, capture_output=True, check=True)
    return result.stdout.strip().splitlines()[-1]


def instrument_type(raw: str) -> str:
    result = subprocess.run([str(REPO / ".venv/bin/python"), "scripts/detect_instrument_type.py", raw],
                            cwd=REPO, text=True, capture_output=True, check=True)
    return result.stdout.strip().splitlines()[-1]


def fetch(raw: str, script: str) -> str:
    result = subprocess.run([str(REPO / ".venv/bin/python"), f"scripts/{script}", raw, DATE],
                            cwd=REPO, text=True, capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError(f"{raw} {script} failed ({result.returncode}): {result.stderr[-3000:]}")
    return result.stdout


def call(ticker: str, stage: str, context: str, model: str = "sonnet") -> tuple[str, str]:
    prompt = (
        f"You are the subagent for pipeline stage {stage}.\n"
        f"The instrument is {ticker}. The analysis date is {DATE}.\n"
        "This is research only. Never execute real or paper trades. Do not use em dashes.\n\n"
        + (SKILLS / ROLE_FILES[stage]).read_text(encoding="utf-8")
        + "\n\nRelevant pipeline context:\n" + context
        + "\nWrite only the requested non-empty report now."
    )
    result = subprocess.run(
        ["claude", "--bare", "-p", "--output-format", "json", "--no-session-persistence",
         "--model", model, "--tools=", prompt],
        cwd=REPO, text=True, capture_output=True, timeout=900, env=os.environ,
    )
    if result.returncode:
        raise RuntimeError(f"{ticker} {stage} Claude failed ({result.returncode}): {result.stderr[-3000:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{ticker} {stage} returned invalid JSON: {result.stdout[-3000:]}") from exc
    response = str(payload.get("result", "")).strip()
    agent_id = str(payload.get("session_id", "")).strip()
    if not response or not agent_id:
        raise RuntimeError(f"{ticker} {stage} returned empty response or missing agent id")
    return response, agent_id


def write_artifact(run: Path, ticker: str, stage: str, response: str, agent_id: str) -> None:
    artifacts = run / "artifacts"
    extra = ""
    if stage == "portfolio_manager":
        extra = ("pipeline_status: complete\nagent_stage_count: 17\n"
                 "bull_bear_rounds: 2\nrisk_debate_rounds: 2\n"
                 f"run_manifest: {run / 'run_manifest.json'}\n")
    front = ("---\n" f"ticker: {ticker}\n" f"analysis_date: {DATE}\n"
             f"stage: {stage}\nstatus: completed\nagent_id: {agent_id}\n" + extra + "---\n\n")
    (artifacts / f"{stage}.md").write_text(front + response + "\n", encoding="utf-8")


def bundle(run: Path, stages: list[str]) -> str:
    return "\n\n".join(
        f"===== {stage} =====\n{(run / 'artifacts' / (stage + '.md')).read_text(encoding='utf-8')}"
        for stage in stages
    )


def run_one(raw: str) -> dict[str, object]:
    ticker = canonical(raw)
    run = RUNS / ticker
    artifacts = run / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    kind = instrument_type(raw)
    fundamentals_script = "fetch_fund_profile.py" if kind in {"ETF", "MUTUALFUND"} else "fetch_fundamentals.py"
    scripts = {
        "market_analyst": "fetch_market_data.py",
        "sentiment_analyst": "fetch_sentiment.py",
        "news_analyst": "fetch_news.py",
        "fundamentals_analyst": fundamentals_script,
    }
    data = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch, raw, script): stage for stage, script in scripts.items()}
        for future in concurrent.futures.as_completed(futures):
            data[futures[future]] = future.result()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(call, ticker, stage, data[stage]): stage for stage in scripts}
        for future in concurrent.futures.as_completed(futures):
            stage = futures[future]
            response, agent_id = future.result()
            write_artifact(run, ticker, stage, response, agent_id)
            print(f"{ticker} completed {stage} {agent_id}", flush=True)

    analysts = bundle(run, list(scripts))
    debate = []
    for stage in ["bull_round_1", "bear_round_1", "bull_round_2", "bear_round_2"]:
        response, agent_id = call(ticker, stage, analysts + "\n\n===== DEBATE SO FAR =====\n" + "\n\n".join(debate))
        write_artifact(run, ticker, stage, response, agent_id)
        debate.append(f"===== {stage} =====\n{response}")
        print(f"{ticker} completed {stage} {agent_id}", flush=True)
    response, agent_id = call(ticker, "research_manager", "===== FULL BULL/BEAR DEBATE =====\n" + "\n\n".join(debate), "opus")
    write_artifact(run, ticker, "research_manager", response, agent_id)
    print(f"{ticker} completed research_manager {agent_id}", flush=True)
    response, agent_id = call(ticker, "trader", bundle(run, ["research_manager"]))
    write_artifact(run, ticker, "trader", response, agent_id)
    print(f"{ticker} completed trader {agent_id}", flush=True)
    risk = []
    base = bundle(run, list(scripts) + ["trader"])
    risk_stages = ["risk_aggressive_round_1", "risk_conservative_round_1", "risk_neutral_round_1",
                   "risk_aggressive_round_2", "risk_conservative_round_2", "risk_neutral_round_2"]
    for stage in risk_stages:
        response, agent_id = call(ticker, stage, base + "\n\n===== RISK DEBATE SO FAR =====\n" + "\n\n".join(risk))
        write_artifact(run, ticker, stage, response, agent_id)
        risk.append(f"===== {stage} =====\n{response}")
        print(f"{ticker} completed {stage} {agent_id}", flush=True)
    final_context = bundle(run, ["research_manager", "trader"]) + "\n\n===== FULL RISK DEBATE =====\n" + "\n\n".join(risk)
    response, agent_id = call(ticker, "portfolio_manager", final_context, "opus")
    write_artifact(run, ticker, "portfolio_manager", response, agent_id)
    print(f"{ticker} completed portfolio_manager {agent_id}", flush=True)
    records = []
    for stage in STAGES:
        lines = (artifacts / f"{stage}.md").read_text(encoding="utf-8").splitlines()
        aid = next(line.split(":", 1)[1].strip() for line in lines if line.startswith("agent_id:"))
        records.append({"stage": stage, "artifact": f"artifacts/{stage}.md", "status": "completed", "agent_id": aid})
    manifest = {"schema_version": 1, "ticker": ticker, "analysis_date": DATE, "status": "completed",
                "agent_stage_count": 17, "stages": records}
    (run / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    validation = subprocess.run([str(REPO / ".venv/bin/python"), "scripts/validate_ticker_pipeline.py", str(run)],
                                cwd=REPO, text=True, capture_output=True)
    if validation.returncode:
        raise RuntimeError(f"{ticker} validation failed: {validation.stdout}\n{validation.stderr}")
    (DECISIONS / f"{DATE}-{ticker}.md").write_text((artifacts / "portfolio_manager.md").read_text(encoding="utf-8"), encoding="utf-8")
    return {"input": raw, "ticker": ticker, "kind": kind, "run": str(run),
            "portfolio_manager": (artifacts / "portfolio_manager.md").read_text(encoding="utf-8")}


def main() -> None:
    load_env()
    RUNS.mkdir(parents=True, exist_ok=True)
    DECISIONS.mkdir(parents=True, exist_ok=True)
    results = []
    for raw in INPUTS:
        print(f"START {raw}", flush=True)
        results.append(run_one(raw))
        print(f"DONE {raw}", flush=True)
    (RUNS / "portfolio_pipeline_results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"ALL COMPLETE {len(results)} holdings", flush=True)


if __name__ == "__main__":
    main()
