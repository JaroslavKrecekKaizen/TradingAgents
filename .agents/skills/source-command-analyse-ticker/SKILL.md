---
name: "source-command-analyse-ticker"
description: "Run the full multi-agent trading analysis pipeline for a single ticker"
---
<!-- GENERATED from .claude/commands/analyse-ticker.md by sync_agentic_commands.py -- DO NOT EDIT -->

# source-command-analyse-ticker

Use this skill when the user asks to run the source command `analyse-ticker`.

## Command Template

Run the full multi-agent trading research pipeline for the given ticker. The pipeline replicates the TradingAgents framework using Codex subagents instead of API calls.

The argument should be a ticker symbol, optionally followed by a date (defaults to today). Examples:
- `/analyse-ticker VUKG.L`
- `/analyse-ticker AAPL 2026-06-13`

## Safety rules

- NEVER execute real trades. This produces research only.
- NEVER commit API keys or secrets.
- Always log decisions before acting on them.
- Every recommendation must include confidence level and risk assessment.
- Do not use em dashes in any output. Use short dashes or rephrase.

## Run artifact contract

Every execution must leave a complete, machine-verifiable evidence trail in the
Obsidian vault. Resolve the supplied ticker or ISIN to its canonical Yahoo
symbol before creating the run directory, then use:

```
/Users/jarda/Documents/ATES/10-projects/trading-system/runs/YYYY-MM-DD/TICKER/
```

Create `artifacts/` inside that directory before spawning the first analyst.
For every subagent completion, immediately write one distinct Markdown artifact
to `artifacts/<stage>.md`. The parent orchestrator, not the subagent, must add
this exact YAML frontmatter using the actual identifier returned for that
subagent:

```markdown
---
ticker: VFEG.L
analysis_date: 2026-08-25
stage: bull_round_1
status: completed
agent_id: <actual subagent identifier>
---

<the unmodified non-empty subagent response>
```

Do not create substitute, combined, planned, fallback, or manually synthesised
stage artifacts. Never use the status values `planned`, `fallback`, or
`manually synthesized`. A failed or empty subagent response is a failed run,
not a reason to manufacture an artifact.

The required stages are exactly these 17 names:

1. `market_analyst`
2. `sentiment_analyst`
3. `news_analyst`
4. `fundamentals_analyst`
5. `bull_round_1`
6. `bear_round_1`
7. `bull_round_2`
8. `bear_round_2`
9. `research_manager`
10. `trader`
11. `risk_aggressive_round_1`
12. `risk_conservative_round_1`
13. `risk_neutral_round_1`
14. `risk_aggressive_round_2`
15. `risk_conservative_round_2`
16. `risk_neutral_round_2`
17. `portfolio_manager`

## Pipeline

Execute these steps in order. Spawn subagents for each role. Each subagent receives the role prompt from the corresponding skill file plus the relevant data context.

### Step 1: Parse arguments and detect instrument type

Extract ticker/ISIN and date from the args. If no date is provided, use today's date (YYYY-MM-DD format). Resolve the input with `tradingagents.dataflows.symbol_utils.normalize_symbol` and use the resolved symbol as `<ticker>` throughout the remainder of the pipeline, including the run directory and all artifact metadata.

Create `<run_dir>/artifacts/` before proceeding. Do not write a normal decision file at this point.

Run the instrument type detection script to determine whether the input is a fund or a stock:
```
.venv/bin/python scripts/detect_instrument_type.py <ticker_or_ISIN>
```

This prints one of: `ETF`, `MUTUALFUND`, `EQUITY`, or `UNKNOWN`. Use this to choose the correct fundamentals script in Step 2.

### Step 2: Fetch data (parallel)

Run all 4 data fetch scripts via Bash. These can run in parallel since they are independent. Pass the original input (ticker or ISIN) to each script - they handle ISIN resolution internally.

**For funds** (instrument type is ETF or MUTUALFUND):
```
.venv/bin/python scripts/fetch_market_data.py <input> <date>
.venv/bin/python scripts/fetch_sentiment.py <input> <date>
.venv/bin/python scripts/fetch_news.py <input> <date>
.venv/bin/python scripts/fetch_fund_profile.py <input> <date>
```

**For stocks** (instrument type is EQUITY or UNKNOWN):
```
.venv/bin/python scripts/fetch_market_data.py <input> <date>
.venv/bin/python scripts/fetch_sentiment.py <input> <date>
.venv/bin/python scripts/fetch_news.py <input> <date>
.venv/bin/python scripts/fetch_fundamentals.py <input> <date>
```

The key difference: funds use `fetch_fund_profile.py` (holdings, sectors, Morningstar) while stocks use `fetch_fundamentals.py` (balance sheet, cash flow, income). The routing is based on instrument type, not input format - an ETF ticker like VUKG.L routes to fund profile, not company fundamentals.

Capture each script's stdout as the data payload for the corresponding analyst.

### Step 3: Analyst reports (parallel)

Spawn 4 analyst subagents in parallel. Each subagent receives:
- The role instructions from `.agents/skills/source-command-<role>/SKILL.md`
- The relevant data from Step 2

The 4 analysts and their data sources:
1. **Market Analyst** - receives market data (OHLCV, indicators, verified snapshot)
2. **Sentiment Analyst** - receives sentiment data (news headlines, StockTwits, Reddit)
3. **News Analyst** - receives news data (ticker news, global macro news)
4. **Fundamentals Analyst** - receives fundamentals data (company overview, financials)

Each agent prompt should follow this template:

```
You are the [Role] in a multi-agent trading research team.
[Read and include the full instructions from the skill file]

The instrument to analyse is `<ticker>`. The analysis date is <date>.

Here is the data for your analysis:

<data from fetch script>

Write your report now.
```

Save each report for the next stage and as its own run artifact: `market_analyst`,
`sentiment_analyst`, `news_analyst`, and `fundamentals_analyst`. Each must use
the run artifact frontmatter contract above.

### Step 4: Bull/Bear debate (sequential, 2 rounds)

Run 2 rounds of debate between bull and bear researchers.

**Round 1 - Bull opens:**
Spawn a bull researcher subagent with:
- All 4 analyst reports from Step 3
- The bull researcher role prompt from `.agents/skills/source-command-bull-researcher/SKILL.md`
- No prior debate history (this is the opening argument)

**Round 1 - Bear responds:**
Spawn a bear researcher subagent with:
- All 4 analyst reports
- The bear researcher role prompt
- The bull's opening argument as "Last bull argument"

**Round 2 - Bull counters:**
Spawn bull again with the full debate history so far and the bear's argument.

**Round 2 - Bear closes:**
Spawn bear again with the full debate history and the bull's latest argument.

Save the four responses immediately as `bull_round_1`, `bear_round_1`,
`bull_round_2`, and `bear_round_2` artifacts.

### Step 5: Research Manager synthesis

Spawn a research manager subagent with:
- The instrument context (ticker)
- The full bull/bear debate history from Step 4
- The research manager role prompt from `.agents/skills/source-command-research-manager/SKILL.md`

Save the investment plan (recommendation, rationale, strategic actions) as the
`research_manager` artifact.

### Step 6: Trader proposal

Spawn a trader subagent with:
- The instrument context
- The Research Manager's investment plan from Step 5
- The trader role prompt from `.agents/skills/source-command-trader/SKILL.md`

Save the transaction proposal (action, reasoning, entry/stop/sizing) as the
`trader` artifact.

### Step 7: Risk debate (sequential, 2 rounds)

Run 2 rounds of the 3-way risk debate. Each debater receives the trader's proposal plus all analyst reports.

**Round 1:**
1. Aggressive risk analyst opens (prompt from `.agents/skills/source-command-risk-aggressive/SKILL.md`)
2. Conservative risk analyst responds (with aggressive argument)
3. Neutral risk analyst responds (with both aggressive and conservative arguments)

**Round 2:**
1. Aggressive counters (with full history)
2. Conservative counters (with full history)
3. Neutral synthesises (with full history)

Save every response separately as `risk_aggressive_round_1`,
`risk_conservative_round_1`, `risk_neutral_round_1`, `risk_aggressive_round_2`,
`risk_conservative_round_2`, and `risk_neutral_round_2` artifacts.

### Step 8: Portfolio Manager final decision

Spawn a portfolio manager subagent with:
- The instrument context
- The Research Manager's investment plan
- The Trader's proposal
- The full risk debate history from Step 7
- The portfolio manager role prompt from `.agents/skills/source-command-portfolio-manager/SKILL.md`

Save its non-empty response as the `portfolio_manager` artifact. Its frontmatter
must additionally contain the following fields. `run_manifest` is the absolute
path to this run's `run_manifest.json`.

```markdown
pipeline_status: complete
agent_stage_count: 17
bull_bear_rounds: 2
risk_debate_rounds: 2
run_manifest: /Users/jarda/Documents/ATES/10-projects/trading-system/runs/YYYY-MM-DD/TICKER/run_manifest.json
```

### Step 9: Build and validate the completed run manifest

After all 17 artifacts exist, create `<run_dir>/run_manifest.json`. It must be
valid JSON with this shape and no missing stage records:

```json
{
  "schema_version": 1,
  "ticker": "VFEG.L",
  "analysis_date": "2026-08-25",
  "status": "completed",
  "agent_stage_count": 17,
  "stages": [
    {
      "stage": "market_analyst",
      "artifact": "artifacts/market_analyst.md",
      "status": "completed",
      "agent_id": "<actual subagent identifier>"
    }
  ]
}
```

The `stages` array must have one record for every required stage above. Its
artifact paths must be relative to `<run_dir>` and each record must repeat the
actual agent ID and completed status from its artifact.

Validate the run before publishing any normal decision file:

```
.venv/bin/python scripts/validate_ticker_pipeline.py <run_dir>
```

If validation fails, stop and report the failure. Keep the artifacts and
manifest for diagnosis, but do not write a file in `decisions/` and do not
present the output as an investment decision.

### Step 10: Save decision

Only after the validator exits successfully, copy the validated
`portfolio_manager` artifact verbatim to the normal decision path. This ensures
the published decision retains its completed-manifest reference and the four
pipeline completion fields.

Path: `/Users/jarda/Documents/ATES/10-projects/trading-system/decisions/YYYY-MM-DD-TICKER.md`

Always write to the vault, never to the repo. The `decisions/` directory already exists in the vault.

```markdown
# Decision: TICKER - ACTION

- **Date:** YYYY-MM-DD
- **Ticker:** TICKER
- **Action:** Buy / Sell / Hold / Overweight / Underweight
- **Confidence:** High / Medium / Low
- **Risk level:** 1-5
- **Rationale:** [1-3 sentence summary from portfolio manager]
- **Bull case:** [key bull argument summary]
- **Bear case:** [key bear argument summary]
- **Risk factors:** [top risks from risk debate]
- **Benchmark:** VWRP.L
```

### Step 11: Report to user

Present the final decision to the user with:
1. The portfolio manager's rating and executive summary
2. The investment thesis
3. Key price levels (entry, stop loss, target)
4. Time horizon
5. A note about where the full decision was saved

## Performance notes

This pipeline spawns exactly 17 subagents total:
- 4 analysts (parallel)
- 4 debate turns (bull/bear x 2 rounds)
- 1 research manager
- 1 trader
- 6 risk debate turns (3 debaters x 2 rounds)
- 1 portfolio manager

All run on Teams subscription tokens (no API cost). Expect 5-10 minutes wall clock time.
