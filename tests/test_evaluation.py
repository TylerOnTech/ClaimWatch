from __future__ import annotations

from claimwatch.evaluation import Exception_, evaluate


def manifest_row(defect_type, rule, table, record):
    return {
        "defect_type": defect_type,
        "expected_rule_id": rule,
        "source_table": table,
        "source_record_id": record,
    }


def test_precision_recall_and_anomaly_separation():
    manifest = [
        manifest_row("reported_before_loss", "DQ009", "raw_claims", "A"),
        manifest_row("orphaned_payment", "DQ014", "raw_claim_payments", "P"),
        manifest_row("invalid_claim_status", "DQ011", "raw_claims", "B"),
    ]
    exceptions = [
        Exception_("DQ009", "deterministic", "raw_claims", "A"),
        Exception_("DQ024", "deterministic", "raw_claims", "A"),  # second rule, same record
        Exception_("DQ014", "deterministic", "raw_claim_payments", "P"),
        Exception_("DQ010", "deterministic", "raw_claims", "X"),  # false positive
        Exception_("DQ021", "anomaly", "raw_claims", "Y"),  # anomalies are not scored
    ]
    result = evaluate(manifest, exceptions)
    assert result.true_positive_records == 2
    assert result.false_positive_records == 1
    assert result.false_negative_records == 1
    assert result.record_precision == round(2 / 3, 4)
    assert result.record_recall == round(2 / 3, 4)
    recall = {r["defect_type"]: r["recall"] for r in result.by_defect_type}
    assert recall == {
        "invalid_claim_status": 0.0,
        "orphaned_payment": 1.0,
        "reported_before_loss": 1.0,
    }
    assert result.anomaly_rules == [{"rule_id": "DQ021", "flagged_records": 1}]


def test_detection_by_wrong_rule_does_not_count_as_recall():
    manifest = [manifest_row("reported_before_loss", "DQ009", "raw_claims", "A")]
    result = evaluate(manifest, [Exception_("DQ010", "deterministic", "raw_claims", "A")])
    assert result.by_defect_type[0]["recall"] == 0.0
    assert result.record_recall == 1.0  # the record itself was flagged
