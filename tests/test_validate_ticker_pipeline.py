"""Unit tests for the artefact gate in the ticker-analysis command."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_ticker_pipeline.py"
_SPEC = importlib.util.spec_from_file_location("validate_ticker_pipeline", _SCRIPT)
assert _SPEC and _SPEC.loader
validator = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(validator)


def _write_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "runs" / "2026-08-25" / "VFEG.L"
    artifacts_dir = run_dir / "artifacts"
    artifacts_dir.mkdir(parents=True)
    manifest_path = run_dir / "run_manifest.json"
    stages = []

    for stage in validator.REQUIRED_STAGES:
        artifact_path = artifacts_dir / f"{stage}.md"
        metadata = {
            "ticker": "VFEG.L",
            "analysis_date": "2026-08-25",
            "stage": stage,
            "status": "completed",
            "agent_id": f"agent-{stage}",
        }
        if stage == "portfolio_manager":
            metadata.update(validator.FINAL_DECISION_FIELDS)
            metadata["run_manifest"] = str(manifest_path)
        frontmatter = "\n".join(f"{key}: {value}" for key, value in metadata.items())
        artifact_path.write_text(f"---\n{frontmatter}\n---\n\nReport for {stage}.\n")
        stages.append(
            {
                "stage": stage,
                "artifact": str(artifact_path.relative_to(run_dir)),
                "status": "completed",
                "agent_id": f"agent-{stage}",
            }
        )

    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "ticker": "VFEG.L",
                "analysis_date": "2026-08-25",
                "status": "completed",
                "agent_stage_count": len(validator.REQUIRED_STAGES),
                "stages": stages,
            }
        )
    )
    return run_dir


@pytest.mark.unit
def test_valid_run_passes(tmp_path):
    assert validator.validate_run(_write_run(tmp_path)) == []


@pytest.mark.unit
def test_missing_stage_is_rejected(tmp_path):
    run_dir = _write_run(tmp_path)
    manifest_path = run_dir / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["stages"] = manifest["stages"][1:]
    manifest_path.write_text(json.dumps(manifest))

    errors = validator.validate_run(run_dir)

    assert any("missing required stages: market_analyst" in error for error in errors)


@pytest.mark.unit
def test_empty_or_misdated_artifacts_are_rejected(tmp_path):
    run_dir = _write_run(tmp_path)
    empty = run_dir / "artifacts" / "news_analyst.md"
    empty.write_text("")
    dated = run_dir / "artifacts" / "market_analyst.md"
    dated.write_text(dated.read_text().replace("analysis_date: 2026-08-25", "analysis_date: 2026-08-24"))

    errors = validator.validate_run(run_dir)

    assert any("news_analyst: artifact is missing or empty" in error for error in errors)
    assert any("market_analyst: artifact analysis_date must match" in error for error in errors)


@pytest.mark.unit
def test_prohibited_stage_status_is_rejected(tmp_path):
    run_dir = _write_run(tmp_path)
    artifact = run_dir / "artifacts" / "bull_round_2.md"
    artifact.write_text(artifact.read_text().replace("status: completed", "status: manually synthesized"))

    errors = validator.validate_run(run_dir)

    assert any("prohibited artifact status" in error for error in errors)


@pytest.mark.unit
def test_manifest_agent_id_must_match_its_artifact(tmp_path):
    run_dir = _write_run(tmp_path)
    manifest_path = run_dir / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["stages"][0]["agent_id"] = "wrong-agent"
    manifest_path.write_text(json.dumps(manifest))

    errors = validator.validate_run(run_dir)

    assert "market_analyst: artifact agent_id must match the manifest" in errors


@pytest.mark.unit
def test_final_decision_requires_manifest_reference_and_completion_fields(tmp_path):
    run_dir = _write_run(tmp_path)
    artifact = run_dir / "artifacts" / "portfolio_manager.md"
    artifact.write_text(
        artifact.read_text()
        .replace("pipeline_status: complete", "pipeline_status: incomplete")
        .replace("run_manifest:", "wrong_manifest:")
    )

    errors = validator.validate_run(run_dir)

    assert "portfolio_manager: pipeline_status must be 'complete'" in errors
    assert "portfolio_manager: run_manifest reference is missing" in errors
