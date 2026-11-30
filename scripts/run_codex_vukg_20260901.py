from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
from pathlib import Path

REPO = Path('/Users/jarda/Repositories/trading-system')
RUN = Path('/Users/jarda/Documents/ATES/10-projects/trading-system/runs/2026-09-01/VUKG.L')
ARTIFACTS = RUN / 'artifacts'
DATE = '2026-09-01'
TICKER = 'VUKG.L'
CODEX_HOME = Path('/private/tmp/codex-vukg')

DATA = {
    'market_analyst': '''Verified market snapshot for VUKG.L, analysis date 2026-09-01.
Latest row: Open 57.90, High 58.18, Low 57.48, Close 58.03, Volume 244910.
Latest indicators: close_10_ema 58.14, close_50_sma 57.26, close_200_sma 54.86, RSI 53.74, Bollinger middle 58.09, upper 58.65, lower 57.54, MACD 0.25, MACD signal 0.30, MACD histogram -0.05, ATR 0.52.
Recent verified closes: 2026-07-21 56.52; 07-22 57.25; 07-23 56.86; 07-24 57.34; 07-27 57.64; 07-28 58.12; 07-29 58.29; 07-30 58.23; 07-31 58.10; 08-03 57.99; 08-04 58.18; 08-05 58.22; 08-06 58.27; 08-07 58.44; 08-10 58.23; 08-11 58.13; 08-12 58.07; 08-13 57.88; 08-14 57.76; 08-17 57.62; 08-18 57.66; 08-19 57.76; 08-20 57.77; 08-21 58.16; 08-24 58.34; 08-25 58.55; 08-26 58.52; 08-27 58.07; 08-28 58.24; 09-01 58.03. Fund context: 52-week high 58.75, low 47.655, 50-day average 57.268, 200-day average 54.9888, YTD return 11.4158%, trailing 3-month return 5.3685%.''',
    'sentiment_analyst': '''Sentiment fetch for VUKG.L on 2026-09-01. Google News returned 20 articles for Vanguard FTSE 100 UCITS ETF / VUKG / FTSE 100 ETF / UK large cap index. Relevant headlines include Vanguard new global ETFs, Vanguard new UK ETFs with fees as low as 0.07% for ISA and SIPP, FTSE 100 edges lower as healthcare and energy weigh, Britain's FTSE 100 slips as banks and energy slide, UK's FTSE 100 closes week in green with Shell gains, FTSE 100 rises awaiting a Jackson Hole speech, and FTSE 100 live with Reckitt and oil majors cushioning a subdued London opening. StockTwits US proxy ISF: Bullish 8 (29%), Bearish 3 (11%), Unlabeled 17, Total 28, mostly dated 2010-2021 and therefore stale, proxy only. Holdings sentiment: HSBA.L unavailable, 10.46% weight. SHEL.L 7.35%: Bullish 4, Bearish 0, Unlabeled 6, Total 10, recent messages. AZN.L 7.33%: Bullish 5, Bearish 0, Unlabeled 5, Total 10, recent messages. The source explicitly reported an HSBA 404 error. Assess coverage and limitations honestly, weight holdings by fund percentage, distinguish proxy from holdings and thematic news, and do not fabricate missing sentiment.''',
    'news_analyst': '''News fetch for VUKG.L, 2026-08-25 to 2026-09-01. Google News returned 20 thematic and fund/index articles. Direct ticker news: none. Top holdings news: HSBA.L 10.46%: market chatter that Barclays, HSBC and Starling pursue Covid-era loan defaulters; HSBC weighs consolidating Singapore business; HSBC and Lloyds expected to take losses on Airband sale; commentary says higher bond yields are a risk but not yet a genuine obstacle. SHEL.L 7.35%: potential ExxonMobil and LyondellBasell bids for Shell US chemicals assets around US$8bn; Shell portfolio reshaping; Strait of Hormuz conflict and US-Iran strikes; oil above $90 in one report; diplomacy removing oil war premium; UK North Sea tax warning; Shell renewable assets sale to TotalEnergies. AZN.L 7.33%: positive Phase 3 Tagrisso plus Orpathys lung cancer result; Enhertu plus pertuzumab EU approval; positive Tezspire Phase 3 eosinophilic esophagitis result; also reports of a failed cardiomyopathy trial creating neutral to negative readthrough. RR.L 4.77%: Rolls-Royce expands Indiana manufacturing with $1bn investment for defense aircraft. ULVR.L 3.87%: Unilever food and ice cream restructuring, Colman's sale, focus on home and personal care, and debate over fair value. Global macro returned only one irrelevant mining assay item. Google headlines also include FTSE 100 weakness from healthcare, energy and banks, FTSE 100 strength with Shell, and investors awaiting Jackson Hole. Cite headline/source names as supplied, distinguish fund/index, holdings, sector, and macro relevance, and state absent sources explicitly.''',
    'fundamentals_analyst': '''Fund profile fetch for VUKG.L on 2026-09-01. Name Vanguard FTSE 100 UCITS ETF GBP Accumulation. Type ETF, currency GBP, LSE, family Vanguard Group (Ireland) Limited. Beta 3Y 0.98. 52-week high 58.75, low 47.655. 50-day average 57.268. 200-day average 54.9888. YTD return 11.4158%. Trailing 3-month return 5.3685%. Previous close 58.24, current price 58.03. Top holdings: HSBA.L HSBC Holdings 10.46%; SHEL.L Shell 7.35%; AZN.L AstraZeneca 7.33%; RR.L Rolls-Royce 4.77%; ULVR.L Unilever 3.87%; BATS.L 3.59%; BP.L 3.35%; GSK.L 2.98%; RIO.L 2.87%; BARC.L 2.69%. Sector weights: Financial Services 26.7%; Consumer Defensive 14.3%; Industrials 13.9%; Healthcare 12.4%; Energy 11.1%; Basic Materials 7.8%; Consumer Cyclical 4.8%; Utilities 4.6%; Communication Services 2.4%; Realestate 1.1%; Technology 0.9%. Asset allocation: Stocks 98.4%, Other 1.6%, Cash 0%. Portfolio metrics corrected: Price/Earnings 15.64x, Price/Book 2.30x, Price/Sales 1.57x, Price/Cashflow 9.62x. Analyze as a fund, not a company, and clearly note unavailable company-style financial statements and absent Morningstar rating/turnover data.'''
}

ROLE_FILES = {
    'market_analyst': 'source-command-market-analyst', 'sentiment_analyst': 'source-command-sentiment-analyst',
    'news_analyst': 'source-command-news-analyst', 'fundamentals_analyst': 'source-command-fundamentals-analyst',
    'bull_round_1': 'source-command-bull-researcher', 'bear_round_1': 'source-command-bear-researcher',
    'bull_round_2': 'source-command-bull-researcher', 'bear_round_2': 'source-command-bear-researcher',
    'research_manager': 'source-command-research-manager', 'trader': 'source-command-trader',
    'risk_aggressive_round_1': 'source-command-risk-aggressive', 'risk_conservative_round_1': 'source-command-risk-conservative',
    'risk_neutral_round_1': 'source-command-risk-neutral', 'risk_aggressive_round_2': 'source-command-risk-aggressive',
    'risk_conservative_round_2': 'source-command-risk-conservative', 'risk_neutral_round_2': 'source-command-risk-neutral',
    'portfolio_manager': 'source-command-portfolio-manager',
}
ORDER = list(ROLE_FILES)


def prompt_for(stage: str) -> str:
    role = REPO / '.agents' / 'skills' / ROLE_FILES[stage] / 'SKILL.md'
    prior: list[str] = []
    if stage in {'bull_round_1', 'bear_round_1', 'bull_round_2', 'bear_round_2'}:
        prior = ORDER[:4] + ORDER[4:ORDER.index(stage)]
    elif stage == 'research_manager': prior = ORDER[4:8]
    elif stage == 'trader': prior = ['research_manager']
    elif stage.startswith('risk_'): prior = ORDER[:4] + ['trader'] + ORDER[10:ORDER.index(stage)]
    elif stage == 'portfolio_manager': prior = ['research_manager', 'trader'] + ORDER[10:16]
    if prior:
        context = '\n\n'.join(f'===== INLINE CONTEXT: {p} =====\n{(ARTIFACTS / (p + ".md")).read_text(encoding="utf-8")}' for p in prior)
    else:
        context = DATA[stage]
    return (f'You are the Codex subagent for pipeline stage {stage}.\nInstrument: {TICKER}. Analysis date: {DATE}.\n'
            'This is research only. Never execute real or paper trades. Do not use em dashes.\n\n'
            f'Here are the complete role instructions, supplied inline by the parent. Do not read any files:\n{role.read_text(encoding="utf-8")}\n\n'
            f'Here is the relevant context, supplied inline by the parent. Do not read any files:\n{context}\n\n'
            'Write only the requested non-empty report as your final response. Do not create artifacts, decisions, or other files.')


def run_agent(stage: str) -> tuple[str, str]:
    out = Path('/private/tmp') / f'vukg_codex_{stage}.txt'
    env = os.environ.copy(); env['CODEX_HOME'] = str(CODEX_HOME)
    p = subprocess.run(['codex', 'exec', '--json', '--ephemeral', '-s', 'read-only', '--add-dir', '/Users/jarda/Documents/ATES', '--add-dir', '/private/tmp', '-C', str(REPO), '-o', str(out), prompt_for(stage)],
                       cwd=REPO, env=env, text=True, capture_output=True, timeout=900)
    if p.returncode != 0: raise RuntimeError(f'{stage}: codex exit {p.returncode}: {p.stdout[-2000:]} {p.stderr[-2000:]}')
    agent_id = ''
    for line in p.stdout.splitlines():
        try: event = json.loads(line)
        except json.JSONDecodeError: continue
        if event.get('type') == 'thread.started': agent_id = str(event.get('thread_id', '')).strip()
    response = out.read_text(encoding='utf-8') if out.exists() else ''
    if not response.strip() or not agent_id: raise RuntimeError(f'{stage}: empty response or missing Codex subagent identifier')
    return response, agent_id


def write_artifact(stage: str, response: str, agent_id: str) -> None:
    extra = ''
    if stage == 'portfolio_manager':
        extra = f'pipeline_status: complete\nagent_stage_count: 17\nbull_bear_rounds: 2\nrisk_debate_rounds: 2\nrun_manifest: {RUN / "run_manifest.json"}\n'
    front = f'---\nticker: {TICKER}\nanalysis_date: {DATE}\nstage: {stage}\nstatus: completed\nagent_id: {agent_id}\n{extra}---\n\n'
    (ARTIFACTS / f'{stage}.md').write_text(front + response, encoding='utf-8')


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(run_agent, stage): stage for stage in ORDER[:4]}
        for future in concurrent.futures.as_completed(futures):
            stage = futures[future]; response, agent_id = future.result(); write_artifact(stage, response, agent_id); print(f'completed {stage} {agent_id}', flush=True)
    for stage in ['risk_conservative_round_1', 'risk_neutral_round_1', 'risk_aggressive_round_2', 'risk_conservative_round_2', 'risk_neutral_round_2', 'portfolio_manager']:
        response, agent_id = run_agent(stage); write_artifact(stage, response, agent_id); print(f'completed {stage} {agent_id}', flush=True)
    records = []
    for stage in ORDER:
        text = (ARTIFACTS / f'{stage}.md').read_text(encoding='utf-8')
        agent_id = next(line.split(':', 1)[1].strip() for line in text.splitlines() if line.startswith('agent_id:'))
        records.append({'stage': stage, 'artifact': f'artifacts/{stage}.md', 'status': 'completed', 'agent_id': agent_id})
    manifest = {'schema_version': 1, 'ticker': TICKER, 'analysis_date': DATE, 'status': 'completed', 'agent_stage_count': 17, 'stages': records}
    (RUN / 'run_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8'); print(f'manifest {RUN / "run_manifest.json"}', flush=True)


if __name__ == '__main__': main()
