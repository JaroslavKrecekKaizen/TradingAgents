#!/usr/bin/env python3
"""Run the VJPB.L single-instrument research pipeline through Claude subagents."""

from pathlib import Path

source = Path(__file__).with_name("run_vfeg_pipeline.py").read_text(encoding="utf-8")
source = source.replace('TICKER = "VFEG.L"', 'TICKER = "VJPB.L"')
source = source.replace('RUN = Path("/Users/jarda/Documents/ATES/10-projects/trading-system/runs") / DATE / TICKER', 'RUN = Path("/Users/jarda/Documents/ATES/10-projects/trading-system/runs") / DATE / TICKER')
source = source.replace('vfeg_20260826_', 'vjpb_20260826_')
source = source.replace('Path("/tmp/vjpb_20260826_fund_profile.txt")', 'Path("/tmp/vjpb_20260826_fund_profile.txt")')
exec(compile(source, str(Path(__file__).with_name("run_vfeg_pipeline.py")), "exec"))
