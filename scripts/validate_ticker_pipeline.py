#!/usr/bin/env python3
"""Validate the evidence trail produced by an ``analyse-ticker`` run.

The command skill writes one Markdown artifact for every agent invocation and a
``run_manifest.json`` that indexes those artifacts.  This script is deliberately
dependency-free so it can be run before a decision is published to the vault.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any


REQUIRED_STAGES = (
    "market_analyst",
    "sentiment_analyst",
    "news_analyst",
    "fundamentals_analyst",
    "bull_round_1",
    "bear_round_1",
    "bull_round_2",
    "bear_round_2",
    "research_manager",
    "trader",
    "risk_aggressive_round_1",
    "risk_conservative_round_1",
    "risk_neutral_round_1",
    "risk_aggressive_round_2",
    "risk_conservative_round_2",
    "risk_neutral_round_2",
    "portfolio_manager",
)

PROHIBITED_STAGE_STATUSES = {"planned", "fallback", "manually synthesized"}
FINAL_DECISION_FIELDS = {
    "pipeline_status": "complete",
    "agent_stage_count": str(len(REQUIRED_STAGES)),
    "bull_bear_rounds": "2",
    "risk_debate_rounds": "2",
}


def _scalar(value: str) -> str:
    """Return a simple frontmatter scalar without optional surrounding quotes."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def parse_frontmatter(text: str, path: Path) -> tuple[dict[str, str], str]:
    """Parse the intentionally small frontmatter format required for artifacts."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{path}: missing opening frontmatter delimiter")

    try:
        end = next(index for index, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration as exc:
        raise ValueError(f"{path}: missing closing frontmatter delimiter") from exc

    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        key, separator, value = line.partition(":")
        if not separator or not key.strip():
            raise ValueError(f"{path}: invalid frontmatter line {line!r}")
        key = key.strip()
        if key in metadata:
            raise ValueError(f"{path}: duplicate frontmatter field {key!r}")
        metadata[key] = _scalar(value)

    return metadata, "\n".join(lines[end + 1 :]).strip()


def _normalise_status(value: Any) -> str:
    return str(value).strip().casefold().replace("-", " ").replace("_", " ")


def _read_manifest(run_dir: Path, errors: list[str]) -> dict[str, Any] | None:
    manifest_path = run_dir / "run_manifest.json"
    if not manifest_path.is_file() or not manifest_path.read_text(encoding="utf-8").strip():
        errors.append(f"missing or empty manifest: {manifest_path}")
        return None
    try:
        parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"invalid JSON in {manifest_path}: {exc.msg}")
        return None
    if not isinstance(parsed, dict):
        errors.append(f"{manifest_path}: manifest root must be an object")
        return None
    return parsed


def _safe_artifact_path(run_dir: Path, relative_path: Any, stage: str, errors: list[str]) -> Path | None:
    if not isinstance(relative_path, str) or not relative_path.strip():
        errors.append(f"{stage}: manifest artifact path is missing")
        return None
    artifact_path = (run_dir / relative_path).resolve()
    if run_dir not in artifact_path.parents:
        errors.append(f"{stage}: artifact path escapes the run directory")
        return None
    return artifact_path


def validate_run(run_dir: Path) -> list[str]:
    """Return all contract violations for a ticker pipeline run."""
    run_dir = run_dir.resolve()
    errors: list[str] = []
    if not run_dir.is_dir():
        return [f"run directory does not exist: {run_dir}"]

    manifest = _read_manifest(run_dir, errors)
    if manifest is None:
        return errors

    ticker = manifest.get("ticker")
    analysis_date = manifest.get("analysis_date")
    if not isinstance(ticker, str) or not ticker.strip():
        errors.append("manifest ticker is missing")
    if not isinstance(analysis_date, str):
        errors.append("manifest analysis_date is missing")
    else:
        try:
            date.fromisoformat(analysis_date)
        except ValueError:
            errors.append(f"manifest analysis_date is invalid: {analysis_date!r}")

    if manifest.get("status") != "completed":
        errors.append("manifest status must be 'completed'")
    if str(manifest.get("agent_stage_count")) != str(len(REQUIRED_STAGES)):
        errors.append(f"manifest agent_stage_count must be {len(REQUIRED_STAGES)}")
    if isinstance(ticker, str) and ticker and run_dir.name != ticker:
        errors.append("run directory ticker does not match manifest ticker")
    if isinstance(analysis_date, str) and run_dir.parent.name != analysis_date:
        errors.append("run directory date does not match manifest analysis_date")

    stages = manifest.get("stages")
    if not isinstance(stages, list):
        return errors + ["manifest stages must be a list"]

    indexed_stages: dict[str, dict[str, Any]] = {}
    for item in stages:
        if not isinstance(item, dict):
            errors.append("manifest contains a non-object stage record")
            continue
        stage = item.get("stage")
        if not isinstance(stage, str):
            errors.append("manifest contains a stage record without a stage name")
            continue
        if stage in indexed_stages:
            errors.append(f"manifest contains duplicate stage {stage!r}")
            continue
        indexed_stages[stage] = item
        status = _normalise_status(item.get("status", ""))
        if status in PROHIBITED_STAGE_STATUSES:
            errors.append(f"{stage}: prohibited stage status {item.get('status')!r}")
        if status != "completed":
            errors.append(f"{stage}: manifest stage status must be 'completed'")

    actual = set(indexed_stages)
    missing = set(REQUIRED_STAGES) - actual
    unexpected = actual - set(REQUIRED_STAGES)
    if missing:
        errors.append(f"missing required stages: {', '.join(sorted(missing))}")
    if unexpected:
        errors.append(f"unexpected stages: {', '.join(sorted(unexpected))}")

    for stage in REQUIRED_STAGES:
        record = indexed_stages.get(stage)
        if record is None:
            continue
        artifact_path = _safe_artifact_path(run_dir, record.get("artifact"), stage, errors)
        if artifact_path is None:
            continue
        if not artifact_path.is_file() or not artifact_path.read_text(encoding="utf-8").strip():
            errors.append(f"{stage}: artifact is missing or empty: {artifact_path}")
            continue
        try:
            metadata, body = parse_frontmatter(artifact_path.read_text(encoding="utf-8"), artifact_path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if not body:
            errors.append(f"{stage}: artifact body is empty")
        for field, expected in (("ticker", ticker), ("analysis_date", analysis_date), ("stage", stage)):
            if metadata.get(field) != expected:
                errors.append(f"{stage}: artifact {field} must match the manifest")
        status = _normalise_status(metadata.get("status", ""))
        if status in PROHIBITED_STAGE_STATUSES:
            errors.append(f"{stage}: prohibited artifact status {metadata.get('status')!r}")
        if status != "completed":
            errors.append(f"{stage}: artifact status must be 'completed'")
        if not metadata.get("agent_id", "").strip():
            errors.append(f"{stage}: artifact agent_id is missing")
        if metadata.get("agent_id") != record.get("agent_id"):
            errors.append(f"{stage}: artifact agent_id must match the manifest")

        if stage == "portfolio_manager":
            for field, expected in FINAL_DECISION_FIELDS.items():
                if metadata.get(field) != expected:
                    errors.append(f"portfolio_manager: {field} must be {expected!r}")
            referenced_manifest = metadata.get("run_manifest")
            if not referenced_manifest:
                errors.append("portfolio_manager: run_manifest reference is missing")
            elif Path(referenced_manifest).expanduser().resolve() != run_dir / "run_manifest.json":
                errors.append("portfolio_manager: run_manifest must reference this completed run manifest")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="runs/YYYY-MM-DD/TICKER directory to validate")
    args = parser.parse_args()

    errors = validate_run(args.run_dir)
    if errors:
        print("Ticker pipeline validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(f"Ticker pipeline validation passed: {args.run_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
