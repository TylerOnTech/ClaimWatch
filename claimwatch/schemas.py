"""Explicit raw table schemas.

One definition drives the Parquet files written by the generator, the BigQuery
load job schemas, and the DuckDB local tables. Every raw column is nullable:
the raw layer must be able to hold defective source records so that dbt can
detect them instead of the load failing.
"""

from __future__ import annotations

from dataclasses import dataclass

import pyarrow as pa

MONEY_PRECISION = 18
MONEY_SCALE = 2

# Logical type -> (pyarrow type, BigQuery type, DuckDB type)
_TYPE_MAP: dict[str, tuple[pa.DataType, str, str]] = {
    "STRING": (pa.string(), "STRING", "VARCHAR"),
    "INT64": (pa.int64(), "INT64", "BIGINT"),
    "BOOL": (pa.bool_(), "BOOL", "BOOLEAN"),
    "DATE": (pa.date32(), "DATE", "DATE"),
    "TIMESTAMP": (pa.timestamp("us", tz="UTC"), "TIMESTAMP", "TIMESTAMPTZ"),
    "MONEY": (
        pa.decimal128(MONEY_PRECISION, MONEY_SCALE),
        "NUMERIC",
        f"DECIMAL({MONEY_PRECISION},{MONEY_SCALE})",
    ),
}

METADATA_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("_source_system", "STRING", "Operational system the record was extracted from"),
    ("_source_record_id", "STRING", "Unique identifier of the extracted row (one per raw row)"),
    ("_batch_id", "STRING", "Monthly extract batch identifier (BATCH-YYYY-MM)"),
    ("_extracted_at", "TIMESTAMP", "Timestamp the source system extract was produced"),
)

# Added by the loaders at ingestion time; not present in generated files.
INGESTED_AT_COLUMN = ("_ingested_at", "TIMESTAMP", "Timestamp the row was loaded to the warehouse")


@dataclass(frozen=True)
class Column:
    name: str
    logical_type: str
    description: str


@dataclass(frozen=True)
class TableSpec:
    name: str
    source_system: str
    columns: tuple[Column, ...]
    partition_column: str | None = None
    cluster_columns: tuple[str, ...] = ()

    @property
    def all_columns(self) -> tuple[Column, ...]:
        return self.columns + tuple(Column(*m) for m in METADATA_COLUMNS)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.all_columns]

    def arrow_schema(self) -> pa.Schema:
        return pa.schema(
            [
                pa.field(c.name, _TYPE_MAP[c.logical_type][0], nullable=True)
                for c in self.all_columns
            ]
        )

    def bigquery_fields(self, include_ingested_at: bool = True) -> list[tuple[str, str, str]]:
        cols = list(self.all_columns)
        if include_ingested_at:
            cols.append(Column(*INGESTED_AT_COLUMN))
        return [(c.name, _TYPE_MAP[c.logical_type][1], c.description) for c in cols]

    def duckdb_columns(self, include_ingested_at: bool = True) -> list[tuple[str, str]]:
        cols = list(self.all_columns)
        if include_ingested_at:
            cols.append(Column(*INGESTED_AT_COLUMN))
        return [(c.name, _TYPE_MAP[c.logical_type][2]) for c in cols]


def _cols(*specs: tuple[str, str, str]) -> tuple[Column, ...]:
    return tuple(Column(*s) for s in specs)


RAW_TABLES: dict[str, TableSpec] = {
    "raw_customers": TableSpec(
        name="raw_customers",
        source_system="POLICY_ADMIN",
        columns=_cols(
            ("customer_id", "STRING", "Customer natural key"),
            ("first_name", "STRING", "Customer first name (synthetic)"),
            ("last_name", "STRING", "Customer last name (synthetic)"),
            ("date_of_birth", "DATE", "Customer date of birth (synthetic)"),
            ("email", "STRING", "Contact email (synthetic)"),
            ("phone", "STRING", "Contact phone (synthetic)"),
            ("street_address", "STRING", "Mailing street address (synthetic)"),
            ("city", "STRING", "Mailing city (synthetic)"),
            ("state_code", "STRING", "Two-letter state code; casing not standardized"),
            ("postal_code", "STRING", "Five-digit ZIP code"),
            ("customer_since", "DATE", "Date the customer relationship began"),
        ),
    ),
    "raw_policies": TableSpec(
        name="raw_policies",
        source_system="POLICY_ADMIN",
        columns=_cols(
            ("policy_id", "STRING", "Policy term natural key"),
            ("policy_number", "STRING", "Customer-facing policy number"),
            ("customer_id", "STRING", "Named insured customer"),
            ("product_code", "STRING", "PERSONAL_AUTO or HOMEOWNERS"),
            ("state_code", "STRING", "Rating state"),
            ("effective_date", "DATE", "Policy term effective date (inclusive)"),
            ("expiration_date", "DATE", "Policy term expiration date (exclusive)"),
            ("term_months", "INT64", "Policy term length in months"),
            ("written_premium", "MONEY", "Written premium for the term"),
            ("issued_at", "TIMESTAMP", "Timestamp the policy term was issued"),
        ),
    ),
    "raw_policy_coverages": TableSpec(
        name="raw_policy_coverages",
        source_system="POLICY_ADMIN",
        columns=_cols(
            ("coverage_id", "STRING", "Policy coverage natural key"),
            ("policy_id", "STRING", "Policy term the coverage belongs to"),
            ("coverage_code", "STRING", "Coverage type code (see ref_coverage_types)"),
            ("limit_amount", "MONEY", "Per-occurrence limit; null when no modeled limit"),
            ("deductible_amount", "MONEY", "Deductible; null when not applicable"),
            ("coverage_premium", "MONEY", "Premium allocated to the coverage"),
        ),
    ),
    "raw_claims": TableSpec(
        name="raw_claims",
        source_system="CLAIMS_MGMT",
        columns=_cols(
            ("claim_id", "STRING", "Claim natural key"),
            ("claim_number", "STRING", "Customer-facing claim number"),
            ("policy_id", "STRING", "Policy term the claim is filed under"),
            ("coverage_id", "STRING", "Policy coverage the claim is filed under"),
            ("adjuster_id", "STRING", "Assigned adjuster; null until assignment"),
            ("loss_cause", "STRING", "Cause of loss; casing not standardized"),
            ("loss_date", "DATE", "Date of loss"),
            ("reported_date", "DATE", "Date the claim was reported (first notice of loss)"),
            ("closed_date", "DATE", "Date the claim was last closed; null when not closed"),
            ("claim_status", "STRING", "Current claim status; casing not standardized"),
            ("loss_state_code", "STRING", "State where the loss occurred"),
            ("loss_description", "STRING", "Free-text loss description"),
        ),
        partition_column="_extracted_at",
        cluster_columns=("claim_id",),
    ),
    "raw_claim_payments": TableSpec(
        name="raw_claim_payments",
        source_system="PAYMENTS",
        columns=_cols(
            ("payment_id", "STRING", "Payment transaction natural key"),
            ("claim_id", "STRING", "Claim the payment applies to"),
            (
                "payment_type",
                "STRING",
                "INDEMNITY, EXPENSE, SUBROGATION_RECOVERY, SALVAGE_RECOVERY, VOID",
            ),
            ("cost_category", "STRING", "LOSS or EXPENSE"),
            ("amount", "MONEY", "Signed amount; recoveries and voids are negative"),
            ("payment_date", "DATE", "Date the payment was issued or recovery received"),
            ("original_payment_id", "STRING", "Payment reversed by a VOID transaction"),
            ("payee_type", "STRING", "Payee category"),
            ("payment_method", "STRING", "CHECK or ACH"),
        ),
        partition_column="_extracted_at",
        cluster_columns=("claim_id", "payment_id"),
    ),
    "raw_claim_reserve_transactions": TableSpec(
        name="raw_claim_reserve_transactions",
        source_system="CLAIMS_MGMT",
        columns=_cols(
            ("reserve_transaction_id", "STRING", "Reserve transaction natural key"),
            ("claim_id", "STRING", "Claim the reserve applies to"),
            ("transaction_type", "STRING", "INITIAL, INCREASE, DECREASE, CLOSE, REOPEN"),
            ("reserve_category", "STRING", "Reserve category (LOSS only in this model)"),
            ("amount", "MONEY", "Signed change to the outstanding case reserve"),
            ("transaction_ts", "TIMESTAMP", "Timestamp the reserve change was recorded"),
        ),
        partition_column="_extracted_at",
        cluster_columns=("claim_id",),
    ),
    "raw_claim_status_history": TableSpec(
        name="raw_claim_status_history",
        source_system="CLAIMS_MGMT",
        columns=_cols(
            ("status_history_id", "STRING", "Status event natural key"),
            ("claim_id", "STRING", "Claim whose status changed"),
            ("status", "STRING", "Status entered: REPORTED, OPEN, IN_REVIEW, CLOSED, REOPENED"),
            ("status_effective_ts", "TIMESTAMP", "Timestamp the status took effect"),
            ("changed_by", "STRING", "Adjuster ID or SYSTEM"),
        ),
        partition_column="_extracted_at",
        cluster_columns=("claim_id",),
    ),
    "raw_adjusters": TableSpec(
        name="raw_adjusters",
        source_system="ADJUSTER_MGMT",
        columns=_cols(
            ("adjuster_id", "STRING", "Adjuster natural key"),
            ("first_name", "STRING", "Adjuster first name (synthetic)"),
            ("last_name", "STRING", "Adjuster last name (synthetic)"),
            ("team", "STRING", "Handling team"),
            ("home_state_code", "STRING", "Primary state handled"),
            ("hire_date", "DATE", "Hire date"),
            ("authority_limit", "MONEY", "Payment authority limit"),
            ("is_active", "BOOL", "Whether the adjuster is currently active"),
        ),
    ),
}

RAW_TABLE_NAMES: tuple[str, ...] = tuple(RAW_TABLES)
