#!/usr/bin/env python3
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
from pathlib import Path

DATE = "2026-09-10"
REPO = Path("/Users/jarda/Repositories/trading-system")
VAULT = Path(os.environ.get("TRADING_VAULT", "/Users/jarda/TradingVault"))
PORTFOLIO = VAULT / "portfolio"
RUNS = VAULT / "runs" / DATE
DECISIONS = VAULT / "decisions"
FINAL_REPORT = DECISIONS / "2026-09-10-PORTFOLIO-Luna_5.6.md"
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


def verify_portfolio_inputs() -> None:
    holding_files = []
    for path in sorted(PORTFOLIO.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^type:\s*holding\s*$", text, re.MULTILINE):
            holding_files.append(path)
    if len(holding_files) != 17:
        raise RuntimeError(f"Expected 17 holding notes, found {len(holding_files)}")
    if len(INPUTS) != 17:
        raise RuntimeError(f"Runner input contract has {len(INPUTS)} inputs, expected 17")


def canonical(raw: str) -> str:
    code = (
        "from tradingagents.dataflows.symbol_utils import normalize_symbol, is_isin; "
        "print(normalize_symbol(%r) if is_isin(%r) else %r)" % (raw, raw, raw)
    )
    result = subprocess.run(
        [str(REPO / ".venv/bin/python"), "-c", code],
        cwd=REPO, text=True, capture_output=True, check=True,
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
    if not result.stdout.strip():
        raise RuntimeError(f"{raw} {script} returned empty data")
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
    try:
        from anthropic import Anthropic
        quick_model = os.environ.get("TRADINGAGENTS_QUICK_THINK_LLM", "claude-sonnet-4-6")
        deep_model = os.environ.get("TRADINGAGENTS_DEEP_THINK_LLM", "claude-opus-4-6")
        client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        message = client.messages.create(
            model=quick_model if model == "sonnet" else deep_model,
            max_tokens=12000,
            messages=[{"role": "user", "content": prompt}],
        )
        response = "\n".join(block.text for block in message.content if getattr(block, "type", "") == "text").strip()
        agent_id = str(message.id).strip()
    except Exception as exc:
        raise RuntimeError(f"{ticker} {stage} Anthropic API failed: {type(exc).__name__}: {exc}") from exc
    if not response or not agent_id:
        raise RuntimeError(f"{ticker} {stage} returned empty response or missing agent id")
    return response, agent_id


def write_artifact(run: Path, ticker: str, stage: str, response: str, agent_id: str) -> None:
    if not response.strip():
        raise RuntimeError(f"{ticker} {stage} returned empty response")
    artifacts = run / "artifacts"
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
    (artifacts / f"{stage}.md").write_text(front + response + "\n", encoding="utf-8")


def bundle(run: Path, stages: list[str]) -> str:
    return "\n\n".join(
        f"===== {stage} =====\n{(run / 'artifacts' / (stage + '.md')).read_text(encoding='utf-8')}"
        for stage in stages
    )


def validate(run: Path) -> None:
    validation = subprocess.run(
        [str(REPO / ".venv/bin/python"), "scripts/validate_ticker_pipeline.py", str(run)],
        cwd=REPO, text=True, capture_output=True,
    )
    if validation.returncode:
        raise RuntimeError(f"{run.name} validation failed: {validation.stdout}\n{validation.stderr}")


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
    data: dict[str, str] = {}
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
    debate: list[str] = []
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
    risk: list[str] = []
    base = bundle(run, list(scripts) + ["trader"])
    risk_stages = [
        "risk_aggressive_round_1", "risk_conservative_round_1", "risk_neutral_round_1",
        "risk_aggressive_round_2", "risk_conservative_round_2", "risk_neutral_round_2",
    ]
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
        artifact = artifacts / f"{stage}.md"
        if not artifact.exists():
            raise RuntimeError(f"{ticker}: missing artifact {stage}")
        lines = artifact.read_text(encoding="utf-8").splitlines()
        aid = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("agent_id:")), "")
        if not aid:
            raise RuntimeError(f"{ticker}: missing agent id for {stage}")
        records.append({"stage": stage, "artifact": f"artifacts/{stage}.md", "status": "completed", "agent_id": aid})
    manifest = {
        "schema_version": 1, "ticker": ticker, "analysis_date": DATE,
        "status": "completed", "agent_stage_count": 17, "stages": records,
    }
    (run / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    validate(run)
    (DECISIONS / f"{DATE}-{ticker}.md").write_text((artifacts / "portfolio_manager.md").read_text(encoding="utf-8"), encoding="utf-8")
    return {
        "input": raw, "ticker": ticker, "kind": kind, "run": str(run),
        "portfolio_manager": (artifacts / "portfolio_manager.md").read_text(encoding="utf-8"),
    }


def portfolio_context(results: list[dict[str, object]]) -> str:
    holding_lines = []
    for path in sorted(PORTFOLIO.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not re.search(r"^type:\s*holding\s*$", text, re.MULTILINE):
            continue
        fields = {}
        for key in ["account", "name", "ticker", "isin", "asset_class", "sector", "value_gbp", "total_cost_gbp", "last_price_gbp", "price_date"]:
            match = re.search(rf"^{re.escape(key)}:\s*(.*?)\s*$", text, re.MULTILINE)
            if match:
                fields[key] = match.group(1).strip().strip('"')
        holding_lines.append(
            " | ".join([fields.get("account", ""), fields.get("name", path.stem), fields.get("ticker", ""),
                        fields.get("isin", ""), fields.get("asset_class", ""), fields.get("sector", ""),
                        fields.get("value_gbp", ""), fields.get("total_cost_gbp", ""),
                        fields.get("last_price_gbp", ""), fields.get("price_date", "")])
        )
    pm_lines = []
    for result in results:
        pm_lines.append(f"===== {result['ticker']} portfolio manager =====\n{result['portfolio_manager']}")
    return (
        f"Analysis date: {DATE}. Location: Europe/London. The LSE is open.\n"
        "This is research only. Never execute real or paper trades. Do not use em dashes.\n"
        "The source portfolio contains these 17 holding records. Values are GBP and are the latest values in the notes:\n"
        "account | name | input ticker or code | ISIN | asset class | sector | value | cost | last price | price date\n"
        + "\n".join(holding_lines)
        + "\n\nValidated holding pipeline outputs:\n"
        + "\n\n".join(pm_lines)
        + "\n\nPipeline result records:\n"
        + json.dumps([{k: v for k, v in r.items() if k != "portfolio_manager"} for r in results], indent=2)
    )


def write_portfolio_report(results: list[dict[str, object]]) -> None:
    prompt = (
        "You are the portfolio-level Research Manager. Produce the final Daily LSE Portfolio Analysis in Markdown.\n"
        "Use only the supplied portfolio records and validated holding portfolio-manager reports.\n"
        "Calculate account and consolidated weights from the supplied GBP values, showing the basis and totals.\n"
        "Include: an executive summary; Vanguard ISA view; AJ Bell ISA view; a consolidated table covering all 17 holdings; "
        "asset allocation by asset class and sector/geography; overlap and diversification analysis; concentration, currency, "
        "and other risks; research-only rebalancing recommendations; prioritised action items per account; and monitoring triggers.\n"
        "For each analysed holding, include its final rating and a concise thesis. For LifeStrategy, clearly mark that it was "
        "not independently ticker-analysed if the supplied records show no ticker. Distinguish current holdings from recommendations.\n"
        "Recommendations must be conditional research guidance, not trade execution instructions. State that no trades were executed.\n"
        "Do not invent prices, ratings, holdings, correlations, or exact exposures not present in the context. If an exact overlap "
        "figure is unavailable, label it as qualitative. Use short dashes or rephrase. Do not use em dashes anywhere.\n"
        "Start with a clear H1 title and finish with a brief data-quality and validation note.\n\n"
        + portfolio_context(results)
    )
    try:
        from anthropic import Anthropic
        deep_model = os.environ.get("TRADINGAGENTS_DEEP_THINK_LLM", "claude-opus-4-6")
        client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        message = client.messages.create(
            model=deep_model,
            max_tokens=16000,
            messages=[{"role": "user", "content": prompt}],
        )
        report = "\n".join(block.text for block in message.content if getattr(block, "type", "") == "text").strip()
    except Exception as exc:
        raise RuntimeError(f"Portfolio synthesis Anthropic API failed: {type(exc).__name__}: {exc}") from exc
    if not report:
        raise RuntimeError("Portfolio synthesis returned an empty report")
    if "—" in report:
        raise RuntimeError("Portfolio synthesis used an em dash; report was not published")
    FINAL_REPORT.write_text(report + "\n", encoding="utf-8")


def final_verify(results: list[dict[str, object]]) -> None:
    if len(results) != 17:
        raise RuntimeError(f"Expected 17 completed holdings, found {len(results)}")
    manifests = list(RUNS.glob("*/run_manifest.json"))
    artifacts = list(RUNS.glob("*/artifacts/*.md"))
    if len(manifests) != 17:
        raise RuntimeError(f"Expected 17 manifests, found {len(manifests)}")
    if len(artifacts) != 289:
        raise RuntimeError(f"Expected 289 stage artifacts, found {len(artifacts)}")
    for manifest in manifests:
        validate(manifest.parent)
    if not FINAL_REPORT.exists() or not FINAL_REPORT.read_text(encoding="utf-8").strip():
        raise RuntimeError(f"Missing or empty final report: {FINAL_REPORT}")


def main() -> None:
    load_env()
    verify_portfolio_inputs()
    RUNS.mkdir(parents=True, exist_ok=True)
    DECISIONS.mkdir(parents=True, exist_ok=True)
    results = []
    for raw in INPUTS:
        print(f"START {raw}", flush=True)
        results.append(run_one(raw))
        print(f"DONE {raw}", flush=True)
    (RUNS / "portfolio_pipeline_results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    write_portfolio_report(results)
    final_verify(results)
    print(f"ALL COMPLETE {len(results)} holdings; 17 manifests; 289 artifacts; {FINAL_REPORT}", flush=True)


if __name__ == "__main__":
    main()
