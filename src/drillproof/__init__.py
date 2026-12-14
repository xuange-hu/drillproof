"""drillproof - backup restore drill verifier.

Zero dependency. Reads a backup manifest and restore-drill records, proves which
backups were actually restored within RTO/RPO, and emits a SHA-256 proof chain
over successful drills. Every finding names the backup and its evidence.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime

SEVERITIES = ("critical", "high", "medium", "low", "info")
SEV_ORDER = {s: i for i, s in enumerate(SEVERITIES)}


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    why: str


RULES: tuple[Rule, ...] = (
    Rule("DR001", "backup never restored", "critical", "no restore drill exists for this backup"),
    Rule("DR002", "stale drill", "high", "last successful drill is older than the allowed age"),
    Rule("DR003", "RTO exceeded", "high", "measured restore time exceeds the target"),
    Rule("DR004", "RPO exceeded", "high", "measured data loss window exceeds the target"),
    Rule("DR005", "failed drill", "critical", "a restore drill recorded failure"),
)
RULE_BY_ID = {r.id: r for r in RULES}


@dataclass(frozen=True)
class Finding:
    source: str
    line: int
    rule: str
    title: str
    severity: str
    why: str
    evidence: str

    def as_dict(self) -> dict:
        return {"source": self.source, "line": self.line, "rule": self.rule,
                "title": self.title, "severity": self.severity, "why": self.why,
                "evidence": self.evidence}


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    backups: int = 0
    drills: int = 0
    proven: int = 0
    proof: str = ""

    def sorted(self) -> list[Finding]:
        return sorted(self.findings, key=lambda f: (SEV_ORDER[f.severity], f.source, f.line, f.rule))

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out

    def as_dict(self) -> dict:
        return {"findings": [f.as_dict() for f in self.sorted()],
                "finding_count": len(self.findings), "counts": self.counts(),
                "backups": self.backups, "drills": self.drills,
                "proven_backups": self.proven, "proof_sha256": self.proof,
                "notes": self.notes, "errors": self.errors}


def proof_chain(entries: list[str]) -> str:
    digest = "0" * 64
    for entry in entries:
        digest = hashlib.sha256((digest + "|" + entry).encode("utf-8")).hexdigest()
    return digest


def _day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def audit(manifest_path: str, drills_path: str, today: date | None = None) -> Report:
    report = Report()
    reference = today or date.today()

    def add(rule_id: str, source: str, line: int, evidence: str) -> None:
        r = RULE_BY_ID[rule_id]
        report.findings.append(Finding(source, max(0, line), r.id, r.title, r.severity, r.why, evidence[:200]))

    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError) as exc:
        report.errors.append(f"{manifest_path}: {exc}")
        return report
    backups = manifest.get("backups") if isinstance(manifest, dict) else None
    if not isinstance(backups, list):
        report.errors.append(f"{manifest_path}: expected a 'backups' list")
        return report
    max_age = int(manifest.get("max_drill_age_days", 30))
    report.backups = len(backups)

    by_backup: dict[str, list[tuple[int, dict]]] = {}
    try:
        with open(drills_path, encoding="utf-8") as fh:
            for lineno, raw in enumerate(fh, 1):
                text = raw.strip()
                if not text:
                    continue
                try:
                    entry = json.loads(text)
                except ValueError as exc:
                    report.errors.append(f"{drills_path}:{lineno}: {exc}")
                    continue
                if not isinstance(entry, dict):
                    continue
                report.drills += 1
                by_backup.setdefault(str(entry.get("backup_id") or ""), []).append((lineno, entry))
    except OSError as exc:
        report.errors.append(f"{drills_path}: {exc}")
        return report

    proven: list[str] = []
    for backup in backups:
        if not isinstance(backup, dict):
            continue
        name = str(backup.get("id") or "")
        if not name:
            continue
        target_rto = float(backup.get("target_rto_h") or 0)
        target_rpo = float(backup.get("target_rpo_h") or 0)
        drills = by_backup.get(name, [])
        if not drills:
            add("DR001", manifest_path.split("/")[-1].split("\\")[-1], 0, f"backup={name} no drill record")
            continue
        good = [(ln, e) for ln, e in drills if str(e.get("result", "")).lower() == "ok"]
        for lineno, entry in drills:
            if str(entry.get("result", "")).lower() != "ok":
                add("DR005", drills_path.split("/")[-1].split("\\")[-1], lineno,
                    f"backup={name} result={entry.get('result')}")
        if not good:
            continue
        latest_ln, latest = max(good, key=lambda pair: str(pair[1].get("ts") or ""))
        drill_day = _day(latest.get("ts"))
        if drill_day and (reference - drill_day).days > max_age:
            add("DR002", drills_path.split("/")[-1].split("\\")[-1], latest_ln,
                f"backup={name} age={(reference - drill_day).days}d max={max_age}d")
        rto, rpo = float(latest.get("rto_h") or 0), float(latest.get("rpo_h") or 0)
        if target_rto and rto > target_rto:
            add("DR003", drills_path.split("/")[-1].split("\\")[-1], latest_ln,
                f"backup={name} rto={rto}h target={target_rto}h")
        if target_rpo and rpo > target_rpo:
            add("DR004", drills_path.split("/")[-1].split("\\")[-1], latest_ln,
                f"backup={name} rpo={rpo}h target={target_rpo}h")
        if rto <= target_rto and rpo <= target_rpo:
            proven.append(f"{name}@{latest.get('ts')}")
    report.proven = len(proven)
    report.proof = proof_chain(sorted(proven))
    if not report.findings:
        report.notes.append("every backup has a passing drill; absence of findings is not proof of real recovery")
    report.notes.append("proof covers drill records only, not actual bytes restored")
    return report


def render_text(report: Report) -> str:
    lines = ["drillproof report",
             f"  backups     : {report.backups}",
             f"  drills      : {report.drills}",
             f"  proven      : {report.proven}",
             f"  proof       : {report.proof}",
             f"  findings    : {len(report.findings)}"]
    for f in report.sorted():
        lines.append(f"  [{f.severity:<8}] {f.rule} {f.source}:{f.line} {f.title}")
        lines.append(f"             evidence: {f.evidence}")
    lines += [f"  note: {n}" for n in report.notes]
    lines += [f"  error: {e}" for e in report.errors]
    return "\n".join(lines)


def render_json(report: Report) -> str:
    return json.dumps(report.as_dict(), indent=2, ensure_ascii=False)


def passes(report: Report, fail_on: str | None) -> bool:
    if not fail_on or fail_on == "none":
        return True
    limit = SEV_ORDER.get(fail_on, len(SEVERITIES))
    return all(SEV_ORDER[f.severity] > limit for f in report.findings)
