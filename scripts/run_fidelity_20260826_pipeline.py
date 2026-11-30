#!/usr/bin/env python3
from pathlib import Path
import concurrent.futures, json, os, subprocess

TICKER='0P00012CU7.L'; DATE='2026-08-26'; REPO=Path('/Users/jarda/Repositories/trading-system')
RUN=Path('/Users/jarda/Documents/ATES/10-projects/trading-system/runs')/DATE/TICKER; ARTIFACTS=RUN/'artifacts'; SKILLS=REPO/'.agents/skills'
ROLE_FILES={s:f'source-command-{f}/SKILL.md' for s,f in [('market_analyst','market-analyst'),('sentiment_analyst','sentiment-analyst'),('news_analyst','news-analyst'),('fundamentals_analyst','fundamentals-analyst'),('bull_round_1','bull-researcher'),('bear_round_1','bear-researcher'),('bull_round_2','bull-researcher'),('bear_round_2','bear-researcher'),('research_manager','research-manager'),('trader','trader'),('risk_aggressive_round_1','risk-aggressive'),('risk_conservative_round_1','risk-conservative'),('risk_neutral_round_1','risk-neutral'),('risk_aggressive_round_2','risk-aggressive'),('risk_conservative_round_2','risk-conservative'),('risk_neutral_round_2','risk-neutral'),('portfolio_manager','portfolio-manager')]}
ORDER=list(ROLE_FILES)
def call(stage, context, model='sonnet'):
    prompt=f'You are the subagent for pipeline stage {stage}.\nThe instrument is {TICKER}. The analysis date is {DATE}.\nThis is research only. Never execute real or paper trades. Do not use em dashes.\n\n'+(SKILLS/ROLE_FILES[stage]).read_text()+ '\n\nRelevant pipeline context:\n'+context+'\nWrite only the requested non-empty report now.'
    p=subprocess.run(['claude','--bare','-p','--output-format','json','--no-session-persistence','--model',model,'--tools=',prompt],cwd=REPO,text=True,capture_output=True,timeout=900,env=os.environ)
    if p.returncode: raise RuntimeError(f'{stage}: claude exit {p.returncode}: {p.stderr[-3000:]}')
    x=json.loads(p.stdout); response=str(x.get('result','')).strip(); aid=str(x.get('session_id','')).strip()
    if not response or not aid: raise RuntimeError(f'{stage}: empty response or missing subagent identifier')
    return response,aid
def write_artifact(stage,response,aid):
    extra=''
    if stage=='portfolio_manager': extra=f'pipeline_status: complete\nagent_stage_count: 17\nbull_bear_rounds: 2\nrisk_debate_rounds: 2\nrun_manifest: {RUN}/run_manifest.json\n'
    (ARTIFACTS/f'{stage}.md').write_text(f'---\nticker: {TICKER}\nanalysis_date: {DATE}\nstage: {stage}\nstatus: completed\nagent_id: {aid}\n{extra}---\n\n{response}\n')
def bundle(stages): return '\n\n'.join(f'===== {s} =====\n{(ARTIFACTS/f"{s}.md").read_text()}' for s in stages)
def main():
    env_file=REPO/'.env'
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                k,v=line.split('=',1); os.environ.setdefault(k.strip(),v.strip().strip("'\""))
    ARTIFACTS.mkdir(parents=True,exist_ok=True)
    data={'market_analyst':Path('/tmp/fidelity_20260826_market.txt').read_text(),'sentiment_analyst':Path('/tmp/fidelity_20260826_sentiment.txt').read_text(),'news_analyst':Path('/tmp/fidelity_20260826_news.txt').read_text(),'fundamentals_analyst':Path('/tmp/fidelity_20260826_fund_profile.txt').read_text()}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        fs={pool.submit(call,s,data[s]):s for s in data}
        for f in concurrent.futures.as_completed(fs):
            s=fs[f]; r,a=f.result(); write_artifact(s,r,a); print('completed',s,a,flush=True)
    analysts=bundle(list(data)); debate=[]
    for s in ['bull_round_1','bear_round_1','bull_round_2','bear_round_2']:
        r,a=call(s,analysts+'\n\n===== DEBATE SO FAR =====\n'+'\n\n'.join(debate)); write_artifact(s,r,a); debate.append(f'===== {s} =====\n{r}'); print('completed',s,a,flush=True)
    r,a=call('research_manager','===== FULL BULL/BEAR DEBATE =====\n'+'\n\n'.join(debate),'opus'); write_artifact('research_manager',r,a); print('completed research_manager',a,flush=True)
    r,a=call('trader',bundle(['research_manager'])); write_artifact('trader',r,a); print('completed trader',a,flush=True)
    risk=[]; base=bundle(list(data)+['trader'])
    for s in ORDER[10:16]:
        r,a=call(s,base+'\n\n===== RISK DEBATE SO FAR =====\n'+'\n\n'.join(risk)); write_artifact(s,r,a); risk.append(f'===== {s} =====\n{r}'); print('completed',s,a,flush=True)
    r,a=call('portfolio_manager',bundle(['research_manager','trader'])+'\n\n===== FULL RISK DEBATE =====\n'+'\n\n'.join(risk),'opus'); write_artifact('portfolio_manager',r,a); print('completed portfolio_manager',a,flush=True)
    rec=[]
    for s in ORDER:
        aid=next(x.split(':',1)[1].strip() for x in (ARTIFACTS/f'{s}.md').read_text().splitlines() if x.startswith('agent_id:')); rec.append({'stage':s,'artifact':f'artifacts/{s}.md','status':'completed','agent_id':aid})
    (RUN/'run_manifest.json').write_text(json.dumps({'schema_version':1,'ticker':TICKER,'analysis_date':DATE,'status':'completed','agent_stage_count':17,'stages':rec},indent=2)+'\n')
if __name__=='__main__': main()
