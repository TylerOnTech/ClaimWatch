"""Detection accuracy evaluation against the synthetic defect manifest.

The manifest is ground truth produced by the defect injector. It is compared
here, outside dbt, with the exceptions the dbt rules engine produced from the
source data alone.

Definitions
-----------
Per defect type (recall): an injected defect is detected when its expected rule
fired on the injected source record.

Per rule (precision): of the records a deterministic rule flagged, the share
that carry any injected defect. Anomaly rules (late reporting, unusually large
payments) are reported with counts only: they flag records for review and have
no ground truth in the manifest.

Record level: deterministic-rule flagged records vs. manifest records.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Exception_:
    rule_id: str
    rule_type: str
    source_table: str
    source_record_id: str


@dataclass
class EvaluationResult:
    injected_defects: int
    deterministic_flagged_records: int
    true_positive_records: int
    false_positive_records: int
    false_negative_records: int
    record_precision: float
    record_recall: float
    record_f1: float
    by_defect_type: list[dict] = field(default_factory=list)
    by_rule: list[dict] = field(default_factory=list)
    anomaly_rules: list[dict] = field(default_factory=list)
    false_positive_examples: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def read_manifest(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(
            f"Defect manifest not found: {path}. Run `make data PROFILE=<profile>` first."
        )
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def evaluate(manifest: list[dict[str, str]], exceptions: list[Exception_]) -> EvaluationResult:
    manifest_records = {(m["source_table"], m["source_record_id"]) for m in manifest}
    fired = {(e.rule_id, e.source_table, e.source_record_id) for e in exceptions}

    by_type: list[dict] = []
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for m in manifest:
        grouped[m["defect_type"]].append(m)
    for defect_type in sorted(grouped):
        entries = grouped[defect_type]
        detected = sum(
            (m["expected_rule_id"], m["source_table"], m["source_record_id"]) in fired
            for m in entries
        )
        by_type.append(
            {
                "defect_type": defect_type,
                "expected_rule_id": entries[0]["expected_rule_id"],
                "injected": len(entries),
                "detected": detected,
                "recall": _ratio(detected, len(entries)),
            }
        )

    deterministic = [e for e in exceptions if e.rule_type == "deterministic"]
    by_rule: list[dict] = []
    rule_records: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for e in deterministic:
        rule_records[e.rule_id].add((e.source_table, e.source_record_id))
    for rule_id in sorted(rule_records):
        records = rule_records[rule_id]
        tp = len(records & manifest_records)
        by_rule.append(
            {
                "rule_id": rule_id,
                "flagged_records": len(records),
                "flagged_with_injected_defect": tp,
                "precision": _ratio(tp, len(records)),
            }
        )

    anomaly_counts = Counter(e.rule_id for e in exceptions if e.rule_type == "anomaly")
    anomaly = [{"rule_id": r, "flagged_records": n} for r, n in sorted(anomaly_counts.items())]

    flagged = {(e.source_table, e.source_record_id) for e in deterministic}
    tp = len(flagged & manifest_records)
    fp_records = sorted(flagged - manifest_records)
    fn = len(manifest_records - flagged)
    precision = _ratio(tp, len(flagged))
    recall = _ratio(tp, len(manifest_records))
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0
    fp_rules: dict[tuple[str, str], list[str]] = defaultdict(list)
    for e in deterministic:
        fp_rules[(e.source_table, e.source_record_id)].append(e.rule_id)

    return EvaluationResult(
        injected_defects=len(manifest),
        deterministic_flagged_records=len(flagged),
        true_positive_records=tp,
        false_positive_records=len(fp_records),
        false_negative_records=fn,
        record_precision=precision,
        record_recall=recall,
        record_f1=f1,
        by_defect_type=by_type,
        by_rule=by_rule,
        anomaly_rules=anomaly,
        false_positive_examples=[
            {"source_table": t, "source_record_id": r, "rules": sorted(fp_rules[(t, r)])}
            for t, r in fp_records[:20]
        ],
    )


def render_markdown(result: EvaluationResult) -> str:
    lines = [
        "| Metric | Value |",
        "|---|---:|",
        f"| Injected defects (manifest) | {result.injected_defects:,} |",
        f"| Records flagged by deterministic rules | {result.deterministic_flagged_records:,} |",
        f"| True positive records | {result.true_positive_records:,} |",
        f"| False positive records | {result.false_positive_records:,} |",
        f"| Missed injected records | {result.false_negative_records:,} |",
        f"| Record-level precision | {result.record_precision:.4f} |",
        f"| Record-level recall | {result.record_recall:.4f} |",
        "",
        "| Defect type | Rule | Injected | Detected | Recall |",
        "|---|---|---:|---:|---:|",
    ]
    lines += [
        f"| {r['defect_type']} | {r['expected_rule_id']} | {r['injected']} "
        f"| {r['detected']} | {r['recall']:.4f} |"
        for r in result.by_defect_type
    ]
    if result.anomaly_rules:
        lines += ["", "| Anomaly rule (no ground truth) | Flagged records |", "|---|---:|"]
        lines += [f"| {r['rule_id']} | {r['flagged_records']} |" for r in result.anomaly_rules]
    return "\n".join(lines)
