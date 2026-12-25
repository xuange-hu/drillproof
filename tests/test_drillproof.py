"""drillproof tests: restore evidence, RTO/RPO, proof chain, exit gate."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from drillproof import audit, passes, proof_chain, render_json, render_text  # noqa: E402

TODAY = date(2026, 12, 10)
BACKUPS = [{"id": "db", "target_rto_h": 1, "target_rpo_h": 0.5}]


def setup(tmp_path: Path, backups=None, drills: list[dict] | None = None):
    m = tmp_path / "manifest.json"
    d = tmp_path / "drills.jsonl"
    m.write_text(json.dumps({"max_drill_age_days": 30, "backups": backups or BACKUPS}), encoding="utf-8")
    d.write_text("\n".join(json.dumps(x) for x in (drills or [])) + "\n", encoding="utf-8")
    return str(m), str(d)


def drill(**kwargs):
    base = dict(backup_id="db", ts="2026-12-05T10:00:00", rto_h=0.5, rpo_h=0.25, result="ok")
    base.update(kwargs)
    return base


def test_clean_drill(tmp_path):
    m, d = setup(tmp_path, drills=[drill()])
    report = audit(m, d, today=TODAY)
    assert not report.findings
    assert report.proven == 1 and report.proof


def test_no_drill(tmp_path):
    m, d = setup(tmp_path)
    report = audit(m, d, today=TODAY)
    assert "DR001" in {f.rule for f in report.findings}


def test_stale_drill(tmp_path):
    m, d = setup(tmp_path, drills=[drill(ts="2026-01-01T10:00:00")])
    report = audit(m, d, today=TODAY)
    assert "DR002" in {f.rule for f in report.findings}


def test_rto_exceeded(tmp_path):
    m, d = setup(tmp_path, drills=[drill(rto_h=4)])
    report = audit(m, d, today=TODAY)
    assert "DR003" in {f.rule for f in report.findings}


def test_rpo_exceeded(tmp_path):
    m, d = setup(tmp_path, drills=[drill(rpo_h=2)])
    report = audit(m, d, today=TODAY)
    assert "DR004" in {f.rule for f in report.findings}


def test_failed_drill(tmp_path):
    m, d = setup(tmp_path, drills=[drill(result="fail")])
    report = audit(m, d, today=TODAY)
    assert "DR005" in {f.rule for f in report.findings}
    assert report.proven == 0


def test_proof_chain_order_sensitive():
    first = proof_chain(["db@2026-12-05", "web@2026-12-01"])
    second = proof_chain(["web@2026-12-01", "db@2026-12-05"])
    assert first != second and len(first) == 64


def test_text_json_and_gate(tmp_path):
    m, d = setup(tmp_path, drills=[drill(result="fail")])
    report = audit(m, d, today=TODAY)
    payload = json.loads(render_json(report))
    assert [f["rule"] for f in payload["findings"]] == [f.rule for f in report.sorted()]
    assert all(f.rule in render_text(report) for f in report.findings)
    assert not passes(report, "critical")

def test_missing_input_exits_two(tmp_path):
    import importlib
    cli = importlib.import_module("drillproof.__main__")
    assert cli.main(['--manifest', str(tmp_path / "missing-input"), '--drills', str(tmp_path / "missing-input")]) == 2
