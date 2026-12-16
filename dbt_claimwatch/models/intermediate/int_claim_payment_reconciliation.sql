-- Grain: one row per extracted payment record (source_record_id).
-- Validates payment transactions, identifies re-sent duplicates, and
-- reconciles cumulative net loss payments against the modeled coverage limit.
--
-- Sign conventions (legitimate negatives are not defects):
--   INDEMNITY, EXPENSE                       amount > 0
--   SUBROGATION_RECOVERY, SALVAGE_RECOVERY   amount < 0, cost_category LOSS
--   VOID                                     amount < 0, reverses an earlier
--                                            payment on the same claim and does
--                                            not exceed it in absolute value

with payments as (
    select
        source_record_id,
        payment_id,
        claim_id,
        payment_type,
        cost_category,
        amount,
        payment_date,
        original_payment_id,
        payee_type,
        payment_method,
        source_system,
        batch_id,
        extracted_at,
        row_number() over (
            partition by payment_id
            order by extracted_at, source_record_id
        ) as payment_record_rank
    from {{ ref('stg_claim_payments') }}
),

-- the canonical claim record carries the coverage used for limit checks
claims as (
    select
        claim_id,
        policy_id,
        coverage_code,
        coverage_limit_amount,
        has_modeled_limit,
        is_coverage_valid_for_claim
    from {{ ref('int_claims_validated') }}
    where is_canonical_record
),

known_claims as (
    select distinct claim_id
    from {{ ref('stg_claims') }}
    where claim_id is not null
),

originals as (
    select
        payment_id,
        claim_id,
        amount,
        payment_date
    from payments
    where payment_record_rank = 1
),

validated as (
    select
        payments.*,
        claims.policy_id,
        claims.coverage_code,
        claims.coverage_limit_amount,
        claims.has_modeled_limit,
        claims.is_coverage_valid_for_claim,
        known_claims.claim_id is not null as is_claim_found,
        case
            when payments.amount is null then 'missing amount'
            when payments.payment_type is null then 'missing payment_type'
            when payments.payment_type not in (
                'INDEMNITY', 'EXPENSE', 'SUBROGATION_RECOVERY', 'SALVAGE_RECOVERY', 'VOID'
            ) then 'unknown payment_type'
            when payments.amount = 0 then 'zero amount'
            when payments.payment_type in ('INDEMNITY', 'EXPENSE') and payments.amount < 0
                then 'negative disbursement'
            when
                payments.payment_type in ('SUBROGATION_RECOVERY', 'SALVAGE_RECOVERY')
                and (payments.amount > 0 or payments.cost_category != 'LOSS')
                then 'recovery must be a negative loss amount'
            when payments.payment_type = 'VOID' and payments.amount > 0 then 'positive void'
            when payments.payment_type = 'VOID' and originals.payment_id is null
                then 'void without a matching original payment'
            when payments.payment_type = 'VOID' and -payments.amount > originals.amount
                then 'void exceeds original payment'
        end as invalid_payment_reason
    from payments
    left join claims
        on payments.claim_id = claims.claim_id
    left join known_claims
        on payments.claim_id = known_claims.claim_id
    -- payment_id is unique in originals (rank = 1): no fan-out
    left join originals
        on
            payments.original_payment_id = originals.payment_id
            and payments.claim_id = originals.claim_id
            and payments.payment_date >= originals.payment_date
),

flagged as (
    select
        *,
        payment_id as natural_key,
        coalesce(payment_id is not null and payment_record_rank > 1, false) as is_duplicate_payment_record,
        invalid_payment_reason is not null as is_invalid_payment,
        coalesce(claim_id is not null and not is_claim_found, false) or claim_id is null as is_orphaned_payment
    from validated
),

-- net loss payments eligible for limit reconciliation: valid, first-seen, on a known claim
eligible_loss_payments as (
    select
        source_record_id,
        claim_id,
        amount,
        sum(amount) over (
            partition by claim_id
            order by payment_date, payment_id
            rows between unbounded preceding and current row
        ) as cumulative_net_loss_paid
    from flagged
    where
        cost_category = 'LOSS'
        and not is_invalid_payment
        and not is_duplicate_payment_record
        and not is_orphaned_payment
),

limit_check as (
    select
        source_record_id,
        cumulative_net_loss_paid,
        cumulative_net_loss_paid - amount as prior_cumulative_net_loss_paid
    from eligible_loss_payments
),

-- distribution of valid indemnity payments by coverage, for the anomaly rule
indemnity_stats as (
    select
        coverage_code,
        count(*) as payment_count,
        avg(cast(amount as {{ dbt.type_float() }})) as mean_amount,
        stddev_samp(cast(amount as {{ dbt.type_float() }})) as stddev_amount
    from flagged
    where
        payment_type = 'INDEMNITY'
        and not is_invalid_payment
        and not is_duplicate_payment_record
        and coverage_code is not null
    group by coverage_code
)

select
    flagged.source_record_id,
    flagged.payment_id,
    flagged.natural_key,
    flagged.claim_id,
    flagged.policy_id,
    flagged.payment_type,
    flagged.cost_category,
    flagged.amount,
    flagged.payment_date,
    flagged.original_payment_id,
    flagged.payee_type,
    flagged.payment_method,
    flagged.source_system,
    flagged.batch_id,
    flagged.extracted_at,
    flagged.payment_record_rank,
    flagged.coverage_code,
    flagged.coverage_limit_amount,
    flagged.invalid_payment_reason,
    limit_check.cumulative_net_loss_paid,
    flagged.is_duplicate_payment_record,
    flagged.is_invalid_payment,
    flagged.is_orphaned_payment,
    -- flag only the payment that first takes the cumulative total over the limit
    coalesce(
        flagged.has_modeled_limit
        and flagged.is_coverage_valid_for_claim
        and flagged.coverage_limit_amount is not null
        and limit_check.cumulative_net_loss_paid > flagged.coverage_limit_amount
        and limit_check.prior_cumulative_net_loss_paid <= flagged.coverage_limit_amount,
        false
    ) as is_coverage_limit_exceeded,
    coalesce(
        flagged.payment_type = 'INDEMNITY'
        and not flagged.is_invalid_payment
        and not flagged.is_duplicate_payment_record
        and indemnity_stats.payment_count >= 30
        and cast(flagged.amount as {{ dbt.type_float() }})
        > indemnity_stats.mean_amount + {{ var('payment_anomaly_stddevs') }} * indemnity_stats.stddev_amount,
        false
    ) as is_unusual_payment_amount
from flagged
left join limit_check
    on flagged.source_record_id = limit_check.source_record_id
left join indemnity_stats
    on flagged.coverage_code = indemnity_stats.coverage_code
