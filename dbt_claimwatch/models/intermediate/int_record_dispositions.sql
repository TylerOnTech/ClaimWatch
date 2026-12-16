-- Grain: one row per evaluated source record (claims, payments, and reserve
-- transactions), whether or not it has exceptions.
--
-- Disposition policy:
--   quarantined  at least one exception with a quarantining severity
--                (var quarantine_severities, default critical and high)
--   warning      only medium/low exceptions; the record stays usable
--   clean        no exceptions
-- A record with several exceptions gets one disposition (the worst severity)
-- and is counted once as a defective record.
--
-- Transactions additionally inherit exclusions from their claim:
--   excluded_parent_claim    the claim's canonical record is quarantined or missing
--   excluded_financial_hold  another transaction on the claim was quarantined by a
--                            non-uniqueness rule, so the claim ledger cannot be
--                            reconciled until it is corrected. Re-sent duplicates
--                            do not trigger a hold: the first-seen copy is used.

with evaluated_records as (
    select
        'raw_claims' as source_table,
        source_record_id,
        natural_key,
        claim_id,
        source_system,
        batch_id,
        extracted_at
    from {{ ref('int_claims_validated') }}
    union all
    select
        'raw_claim_payments' as source_table,
        source_record_id,
        natural_key,
        claim_id,
        source_system,
        batch_id,
        extracted_at
    from {{ ref('int_claim_payment_reconciliation') }}
    union all
    select
        'raw_claim_reserve_transactions' as source_table,
        source_record_id,
        natural_key,
        claim_id,
        source_system,
        batch_id,
        extracted_at
    from {{ ref('int_claim_reserve_balances') }}
),

exception_summary as (
    select
        source_table,
        source_record_id,
        count(*) as exception_count,
        sum(case when severity = 'critical' then 1 else 0 end) as critical_exception_count,
        sum(case when severity = 'high' then 1 else 0 end) as high_exception_count,
        sum(case when severity = 'medium' then 1 else 0 end) as medium_exception_count,
        sum(case when severity = 'low' then 1 else 0 end) as low_exception_count,
        min(severity_rank) as worst_severity_rank,
        max(case when is_quarantining then 1 else 0 end) = 1 as has_quarantining_exception,
        max(case when is_quarantining and rule_category != 'uniqueness' then 1 else 0 end) = 1
            as is_ledger_blocking
    from {{ ref('int_claim_data_quality_violations') }}
    group by source_table, source_record_id
),

record_level as (
    select
        evaluated_records.*,
        coalesce(exception_summary.exception_count, 0) as exception_count,
        coalesce(exception_summary.critical_exception_count, 0) as critical_exception_count,
        coalesce(exception_summary.high_exception_count, 0) as high_exception_count,
        coalesce(exception_summary.medium_exception_count, 0) as medium_exception_count,
        coalesce(exception_summary.low_exception_count, 0) as low_exception_count,
        case exception_summary.worst_severity_rank
            when 1 then 'critical' when 2 then 'high' when 3 then 'medium' when 4 then 'low'
        end as worst_severity,
        case
            when exception_summary.has_quarantining_exception then 'quarantined'
            when exception_summary.exception_count > 0 then 'warning'
            else 'clean'
        end as record_disposition,
        coalesce(exception_summary.is_ledger_blocking, false) as is_ledger_blocking
    from evaluated_records
    left join exception_summary
        on
            evaluated_records.source_table = exception_summary.source_table
            and evaluated_records.source_record_id = exception_summary.source_record_id
),

reportable_claims as (
    -- claims.natural_key = claim_id; at most one canonical record per claim
    select claims.claim_id
    from {{ ref('int_claims_validated') }} as claims
    inner join record_level
        on
            record_level.source_table = 'raw_claims'
            and claims.source_record_id = record_level.source_record_id
    where
        claims.is_canonical_record
        and record_level.record_disposition != 'quarantined'
),

held_claims as (
    select distinct claim_id
    from record_level
    where
        source_table != 'raw_claims'
        and is_ledger_blocking
        and claim_id is not null
)

select
    record_level.source_table,
    record_level.source_record_id,
    record_level.natural_key,
    record_level.claim_id,
    record_level.source_system,
    record_level.batch_id,
    record_level.extracted_at,
    record_level.exception_count,
    record_level.critical_exception_count,
    record_level.high_exception_count,
    record_level.medium_exception_count,
    record_level.low_exception_count,
    record_level.worst_severity,
    record_level.record_disposition,
    record_level.is_ledger_blocking,
    case
        when record_level.record_disposition = 'quarantined' then 'quarantined'
        when record_level.source_table != 'raw_claims' and reportable_claims.claim_id is null
            then 'excluded_parent_claim'
        when record_level.source_table != 'raw_claims' and held_claims.claim_id is not null
            then 'excluded_financial_hold'
        else record_level.record_disposition
    end as reporting_status,
    case
        when record_level.record_disposition = 'quarantined' then false
        when record_level.source_table != 'raw_claims' and reportable_claims.claim_id is null then false
        when record_level.source_table != 'raw_claims' and held_claims.claim_id is not null then false
        else true
    end as is_reporting_eligible
from record_level
left join reportable_claims
    on record_level.claim_id = reportable_claims.claim_id
left join held_claims
    on record_level.claim_id = held_claims.claim_id
