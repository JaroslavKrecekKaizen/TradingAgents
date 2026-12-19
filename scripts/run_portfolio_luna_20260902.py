#!/usr/bin/env python3
"""Run the full Luna portfolio research pipeline for 2026-09-02."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
from pathlib import Path

DATE = os.environ.get("PORTFOLIO_ANALYSIS_DATE", "2026-09-02")
REPO = Path("/Users/jarda/Repositories/trading-system")
VAULT = Path(os.environ.get("TRADING_VAULT", "/Users/jarda/TradingVault"))
RUNS = VAULT / "runs" / DATE
DECISIONS = VAULT / "decisions"
PORTFOLIO = VAULT / "portfolio"
SKILLS = REPO / ".agents" / "skills"

# Broker identifiers in the fund notes are not Yahoo symbols. The ISINs are
# therefore used for those holdings, as required by the ticker pipeline.
INPUTS = [
    ("Vanguard FTSE 100 UCITS ETF GBP Acc.md", "VUKG.L"),
    ("Vanguard FTSE All-World UCITS ETF USD Acc.md", "VWRP.L"),
    ("Vanguard FTSE Emerging Markets UCITS ETF USD Acc.md", "VFEG.L"),
    ("Vanguard FTSE Japan UCITS ETF USD Acc.md", "VJPB.L"),
    ("LifeStrategy 100.md", "GB00B41XG308"),
    ("Invesco Physical Gold ETC GBP.md", "SGLP.L"),
    ("WisdomTree Physical Gold GBP.md", "PHGP.L"),
    ("L&G Global Technology Index Fund I Acc.md", "GB00B0CNH163"),
    ("Fidelity Global Technology Fund W-Acc-GBP.md", "LU1033663649"),
    ("Janus Henderson Global Financials Fund I Acc.md", "GB0031919235"),
    ("Polar Capital Global Insurance Fund I Acc.md", "IE00B5339C57"),
    ("L&G Global Infrastructure Index Fund I Acc.md", "GB00BF0TZG22"),
    ("Fidelity Index Emerging Markets P Acc.md", "GB00BHZK8D21"),
    ("VanEck Defense ETF A USD Acc GBP.md", "DFNG.L"),
    ("WisdomTree Europe Defence UCITS ETF EUR Acc GBP.md", "WDEP.L"),
    ("WisdomTree Strategic Metals & Rare Earths Miners ETF USD Acc GBP.md", "WREE.L"),
    ("Global X Uranium ETF USD Acc GBP.md", "URNG.L"),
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


def parse_value(raw: str) -> object:
    value = raw.strip().strip('"').strip("'")
    if value.lower() in {"null", "none"}:
        return None
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if re.fullmatch(r"[-+]?\d+", value):
        return int(value)
    if re.fullmatch(r"[-+]?(?:\d+\.\d*|\.\d+)", value):
        return float(value)
    return value


def frontmatter(path: Path) -> dict[str, object]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"missing frontmatter: {path}")
    result: dict[str, object] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return result
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            result[key.strip()] = parse_value(value)
    raise ValueError(f"unterminated frontmatter: {path}")


def canonical(raw: str) -> str:
    code = (
        "from tradingagents.dataflows.symbol_utils import normalize_symbol, is_isin; "
        "print(normalize_symbol(%r) if is_isin(%r) else %r)" % (raw, raw, raw)
    )
    result = subprocess.run(
        [str(REPO / ".venv/bin/python"), "-c", code], cwd=REPO,
        text=True, capture_output=True, check=True,
    )
    return result.stdout.strip().splitlines()[-1]


def instrument_type(raw: str) -> str:
    result = subprocess.run(
        [str(REPO / ".venv/bin/python"), "scripts/detect_instrument_type.py", raw],
        cwd=REPO, text=True, capture_output=True, check=True,
    )
    return result.stdout.strip().splitlines()[-1]


def fetch(raw: str, script: str) -> str:
    result = subprocess.run(
        [str(REPO / ".venv/bin/python"), f"scripts/{script}", raw, DATE],
        cwd=REPO, text=True, capture_output=True, timeout=300,
    )
    if result.returncode:
        raise RuntimeError(f"{raw} {script} failed ({result.returncode}): {result.stderr[-3000:]}")
    return result.stdout


def run_agent(ticker: str, stage: str, context: str) -> tuple[str, str]:
    role = (SKILLS / ROLE_FILES[stage]).read_text(encoding="utf-8")
    prompt = (
        f"You are the Codex subagent for pipeline stage {stage}.\n"
        f"Instrument: {ticker}. Analysis date: {DATE}.\n"
        "This is research only. Never execute real or paper trades. Do not use em dashes.\n\n"
        "Here are the complete role instructions, supplied inline by the parent. Do not read files:\n"
        + role + "\n\nRelevant pipeline context, supplied inline by the parent:\n"
        + context + "\n\nWrite only the requested non-empty report as your final response."
    )
    safe_ticker = re.sub(r"[^A-Za-z0-9_.-]", "_", ticker)
    output = Path("/private/tmp") / f"portfolio_luna_{DATE}_{safe_ticker}_{stage}.md"
    env = os.environ.copy()
    result = subprocess.run(
        ["codex", "exec", "--json", "--ephemeral", "-s", "read-only",
         "--add-dir", str(VAULT), "--add-dir", "/private/tmp", "-C", str(REPO),
         "-o", str(output), prompt],
        cwd=REPO, env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=900,
    )
    if result.returncode:
        raise RuntimeError(f"{ticker} {stage} Codex failed ({result.returncode}): {result.stderr[-3000:]} {result.stdout[-2000:]}")
    agent_id = ""
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "thread.started":
            agent_id = str(event.get("thread_id", "")).strip()
    response = output.read_text(encoding="utf-8").strip() if output.exists() else ""
    if not response or not agent_id:
        raise RuntimeError(f"{ticker} {stage} returned empty response or missing agent id")
    return response, agent_id


def write_artifact(run: Path, ticker: str, stage: str, response: str, agent_id: str) -> None:
    extra = ""
    if stage == "portfolio_manager":
        extra = (
            "pipeline_status: complete\nagent_stage_count: 17\n"
            "bull_bear_rounds: 2\nrisk_debate_rounds: 2\n"
            f"run_manifest: {run / 'run_manifest.json'}\n"
        )
    front = (
        "---\n" f"ticker: {ticker}\n" f"analysis_date: {DATE}\n"
        f"stage: {stage}\nstatus: completed\nagent_id: {agent_id}\n"
        + extra + "---\n\n"
    )
    (run / "artifacts" / f"{stage}.md").write_text(front + response + "\n", encoding="utf-8")


def existing_artifact(run: Path, stage: str) -> str | None:
    path = run / "artifacts" / f"{stage}.md"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").strip()
    if not text or "status: completed" not in text or "agent_id:" not in text:
        return None
    return text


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
    completed = existing_artifact(run, "portfolio_manager")
    if completed and (run / "run_manifest.json").exists():
        validation = subprocess.run(
            [str(REPO / ".venv/bin/python"), "scripts/validate_ticker_pipeline.py", str(run)],
            cwd=REPO, text=True, capture_output=True,
        )
        if validation.returncode == 0:
            print(f"{ticker} already complete and validated", flush=True)
            return {"input": raw, "ticker": ticker, "run": str(run),
                    "portfolio_manager": completed}

    kind = instrument_type(raw)
    fundamentals_script = "fetch_fund_profile.py" if kind in {"ETF", "MUTUALFUND"} else "fetch_fundamentals.py"
    scripts = {
        "market_analyst": "fetch_market_data.py",
        "sentiment_analyst": "fetch_sentiment.py",
        "news_analyst": "fetch_news.py",
        "fundamentals_analyst": fundamentals_script,
    }
    data: dict[str, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(fetch, raw, script): stage
            for stage, script in scripts.items()
            if existing_artifact(run, stage) is None
        }
        for future in concurrent.futures.as_completed(futures):
            data[futures[future]] = future.result()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(run_agent, ticker, stage, data[stage]): stage
            for stage in scripts
            if existing_artifact(run, stage) is None
        }
        for future in concurrent.futures.as_completed(futures):
            stage = futures[future]
            response, agent_id = future.result()
            write_artifact(run, ticker, stage, response, agent_id)
            print(f"{ticker} completed {stage} {agent_id}", flush=True)

    analyst_stages = list(scripts)
    debate: list[str] = []
    for stage in ["bull_round_1", "bear_round_1", "bull_round_2", "bear_round_2"]:
        prior = existing_artifact(run, stage)
        if prior:
            response = prior.split("---\n\n", 1)[-1].strip()
            debate.append(f"===== {stage} =====\n{response}")
            continue
        context = bundle(run, analyst_stages) + "\n\n===== DEBATE SO FAR =====\n" + "\n\n".join(debate)
        response, agent_id = run_agent(ticker, stage, context)
        write_artifact(run, ticker, stage, response, agent_id)
        debate.append(f"===== {stage} =====\n{response}")
        print(f"{ticker} completed {stage} {agent_id}", flush=True)

    prior = existing_artifact(run, "research_manager")
    if prior:
        research_manager = prior.split("---\n\n", 1)[-1].strip()
    else:
        research_manager, agent_id = run_agent(
            ticker, "research_manager", "===== FULL BULL/BEAR DEBATE =====\n" + "\n\n".join(debate)
        )
        write_artifact(run, ticker, "research_manager", research_manager, agent_id)
        print(f"{ticker} completed research_manager {agent_id}", flush=True)

    prior = existing_artifact(run, "trader")
    if prior:
        trader = prior.split("---\n\n", 1)[-1].strip()
    else:
        trader, agent_id = run_agent(ticker, "trader", bundle(run, ["research_manager"]))
        write_artifact(run, ticker, "trader", trader, agent_id)
        print(f"{ticker} completed trader {agent_id}", flush=True)

    risk: list[str] = []
    risk_stages = [
        "risk_aggressive_round_1", "risk_conservative_round_1", "risk_neutral_round_1",
        "risk_aggressive_round_2", "risk_conservative_round_2", "risk_neutral_round_2",
    ]
    base = bundle(run, analyst_stages + ["trader"])
    for stage in risk_stages:
        prior = existing_artifact(run, stage)
        if prior:
            response = prior.split("---\n\n", 1)[-1].strip()
        else:
            response, agent_id = run_agent(
                ticker, stage, base + "\n\n===== RISK DEBATE SO FAR =====\n" + "\n\n".join(risk)
            )
            write_artifact(run, ticker, stage, response, agent_id)
            print(f"{ticker} completed {stage} {agent_id}", flush=True)
        risk.append(f"===== {stage} =====\n{response}")

    prior = existing_artifact(run, "portfolio_manager")
    if prior:
        final = prior
    else:
        final_response, agent_id = run_agent(
            ticker, "portfolio_manager",
            bundle(run, ["research_manager", "trader"])
            + "\n\n===== FULL RISK DEBATE =====\n" + "\n\n".join(risk),
        )
        write_artifact(run, ticker, "portfolio_manager", final_response, agent_id)
        final = (run / "artifacts" / "portfolio_manager.md").read_text(encoding="utf-8").strip()
        print(f"{ticker} completed portfolio_manager {agent_id}", flush=True)

    records = []
    for stage in STAGES:
        text = (artifacts / f"{stage}.md").read_text(encoding="utf-8")
        agent_id = next(line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("agent_id:"))
        records.append({"stage": stage, "artifact": f"artifacts/{stage}.md",
                        "status": "completed", "agent_id": agent_id})
    manifest = {"schema_version": 1, "ticker": ticker, "analysis_date": DATE,
                "status": "completed", "agent_stage_count": 17, "stages": records}
    (run / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    validation = subprocess.run(
        [str(REPO / ".venv/bin/python"), "scripts/validate_ticker_pipeline.py", str(run)],
        cwd=REPO, text=True, capture_output=True,
    )
    if validation.returncode:
        raise RuntimeError(f"{ticker} validation failed: {validation.stdout}\n{validation.stderr}")
    decision_path = DECISIONS / f"{DATE}-{ticker}.md"
    decision_path.write_text((artifacts / "portfolio_manager.md").read_text(encoding="utf-8"), encoding="utf-8")
    return {"input": raw, "ticker": ticker, "run": str(run), "portfolio_manager": final}


def portfolio_context(results: list[dict[str, object]]) -> str:
    holdings = []
    for filename, raw in INPUTS:
        note = PORTFOLIO / filename
        metadata = frontmatter(note)
        entry = {key: metadata.get(key) for key in (
            "name", "account", "ticker", "isin", "asset_class", "sector", "units",
            "avg_cost_gbp", "last_price_gbp", "total_cost_gbp", "value_gbp", "change_gbp",
            "price_date", "is_benchmark",
        )}
        entry["source_note"] = filename
        entry["analysis_input"] = raw
        entry["canonical_ticker"] = next(r["ticker"] for r in results if r["input"] == raw)
        holdings.append(entry)
    dashboard_text = (PORTFOLIO / "Portfolio Dashboard.md").read_text(encoding="utf-8")
    cash_match = re.search(r"Vanguard ISA cash available:\s*£([\d,]+\.\d+)", dashboard_text)
    separately_reported_cash_gbp = float(cash_match.group(1).replace(",", "")) if cash_match else None
    managers = []
    for result in results:
        managers.append({"ticker": result["ticker"], "input": result["input"],
                         "portfolio_manager_artifact": result["portfolio_manager"]})
    return json.dumps({"analysis_date": DATE, "holdings": holdings,
                       "separately_reported_cash_gbp": separately_reported_cash_gbp,
                       "validated_manager_reports": managers}, indent=2, ensure_ascii=False)


def synthesize(results: list[dict[str, object]]) -> str:
    context = portfolio_context(results)
    prompt = (
        "You are the final portfolio synthesis agent for the Luna_5.6 daily ISA research run.\n"
        f"Analysis date: {DATE}, Europe/London. Benchmark: VWRP.L.\n"
        "This is research only. Never execute real or paper trades. Do not use em dashes.\n\n"
        "Using the complete structured holding snapshot and the 17 validated portfolio-manager reports below, "
        "write a self-contained Markdown report titled '# Final ISA Portfolio Report - Luna_5.6'. "
        "Include: scope and validation, executive conclusion, separate Vanguard ISA and AJ Bell ISA tables, "
        "consolidated holdings table, asset allocation, correlation and diversification, portfolio-level risks, "
        "prioritised research-only rebalancing recommendations, account-specific action items and monitoring "
        "triggers, and completion/limitations. Calculate weights from the supplied value_gbp fields, keep separately "
        "reported cash distinct if present in the notes/dashboard, avoid inventing look-through allocations, and "
        "label stale prices or missing data. Ratings and price levels must come from the corresponding validated "
        "manager report. Explicitly state that no real or paper trades were executed and that the report is not an "
        "execution instruction.\n\nSTRUCTURED CONTEXT:\n" + context
    )
    output = Path("/private/tmp") / f"portfolio_luna_{DATE}_synthesis.md"
    env = os.environ.copy()
    result = subprocess.run(
        ["codex", "exec", "--json", "--ephemeral", "-s", "read-only",
         "--add-dir", str(VAULT), "--add-dir", "/private/tmp", "-C", str(REPO),
         "-o", str(output), prompt],
        cwd=REPO, env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=1200,
    )
    if result.returncode:
        raise RuntimeError(f"portfolio synthesis failed ({result.returncode}): {result.stderr[-3000:]} {result.stdout[-2000:]}")
    report = output.read_text(encoding="utf-8").strip() if output.exists() else ""
    if not report:
        raise RuntimeError("portfolio synthesis returned an empty report")
    return report + "\n"


def main() -> None:
    load_env()
    RUNS.mkdir(parents=True, exist_ok=True)
    DECISIONS.mkdir(parents=True, exist_ok=True)
    results = []
    for filename, raw in INPUTS:
        print(f"START {raw} ({filename})", flush=True)
        results.append(run_one(raw))
        print(f"DONE {raw}", flush=True)
    (RUNS / "portfolio_pipeline_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    report = synthesize(results)
    report_path = DECISIONS / f"{DATE}-PORTFOLIO-Luna_5.6.md"
    report_path.write_text(report, encoding="utf-8")
    print(f"REPORT {report_path}", flush=True)
    print(f"ALL COMPLETE {len(results)} holdings", flush=True)


if __name__ == "__main__":
    main()
