-- Grain: one row per extracted claim record (source_record_id).
-- Every staged claim record is kept, including defective ones. Each data
-- quality rule that applies to claims is evaluated here as a boolean flag;
-- rule metadata lives in the dq_rules() macro catalog.

with claims as (
    select
        source_record_id,
        claim_id,
        claim_number,
        policy_id,
        coverage_id,
        adjuster_id,
        loss_cause,
        loss_date,
        reported_date,
        closed_date,
        claim_status,
        loss_state_code,
        source_system,
        batch_id,
        extracted_at,
        -- earliest extract of a claim_id is authoritative; later ones are re-sends
        row_number() over (
            partition by claim_id
            order by extracted_at, source_record_id
        ) as claim_record_rank
    from {{ ref('stg_claims') }}
),

coverage_validation as (
    select
        source_record_id,
        product_code,
        policy_state_code,
        policy_effective_date,
        policy_expiration_date,
        coverage_code,
        coverage_group,
        coverage_limit_amount,
        has_modeled_limit,
        is_coverage_valid_for_claim,
        is_policy_not_found,
        is_invalid_coverage_reference,
        is_loss_outside_policy_period,
        is_incompatible_loss_cause
    from {{ ref('int_policy_coverage_validation') }}
),

adjusters as (
    select distinct adjuster_id
    from {{ ref('stg_adjusters') }}
    where adjuster_id is not null
),

lifecycle as (
    select
        claim_id,
        latest_status,
        reopen_count,
        first_closed_ts,
        last_closed_ts
    from {{ ref('int_claim_lifecycle') }}
),

-- pre-aggregate the reserve ledger to one row per claim before joining
reserve_position as (
    select
        claim_id,
        sum(amount) as outstanding_reserve_from_ledger
    from {{ ref('int_claim_reserve_balances') }}
    where is_posted_to_ledger
    group by claim_id
),

joined as (
    select
        claims.*,
        claims.claim_id as natural_key,
        claims.claim_record_rank = 1 and claims.claim_id is not null as is_canonical_record,
        coverage_validation.product_code,
        coverage_validation.policy_state_code,
        coverage_validation.policy_effective_date,
        coverage_validation.policy_expiration_date,
        coverage_validation.coverage_code,
        coverage_validation.coverage_group,
        coverage_validation.coverage_limit_amount,
        coverage_validation.has_modeled_limit,
        coverage_validation.is_coverage_valid_for_claim,
        coverage_validation.is_policy_not_found,
        coverage_validation.is_invalid_coverage_reference,
        coverage_validation.is_loss_outside_policy_period,
        coverage_validation.is_incompatible_loss_cause,
        adjusters.adjuster_id is not null as is_adjuster_found,
        lifecycle.latest_status as history_latest_status,
        coalesce(lifecycle.reopen_count, 0) as reopen_count,
        coalesce(reserve_position.outstanding_reserve_from_ledger, 0) as outstanding_reserve_from_ledger,
        {{ days_between('claims.loss_date', 'claims.reported_date') }} as reporting_lag_days,  -- noqa: LT05
        case
            when claims.claim_status = 'CLOSED' and claims.closed_date >= claims.reported_date
                then {{ days_between('claims.reported_date', 'claims.closed_date') }}
        end as settlement_days,
        concat(
            case when claims.claim_id is null then 'claim_id ' else '' end,
            case when claims.coverage_id is null then 'coverage_id ' else '' end,
            case when claims.loss_cause is null then 'loss_cause ' else '' end,
            case when claims.loss_date is null then 'loss_date ' else '' end,
            case when claims.reported_date is null then 'reported_date ' else '' end,
            case when claims.claim_status is null then 'claim_status ' else '' end
        ) as missing_required_attributes
    from claims
    left join coverage_validation
        on claims.source_record_id = coverage_validation.source_record_id
    left join adjusters
        on claims.adjuster_id = adjusters.adjuster_id
    left join lifecycle
        on claims.claim_id = lifecycle.claim_id
    left join reserve_position
        on claims.claim_id = reserve_position.claim_id
)

select
    *,
    coalesce(claim_id is not null and claim_record_rank > 1, false) as is_duplicate_claim_record,
    policy_id is null as is_missing_policy_reference,
    trim(missing_required_attributes) != '' as is_missing_required_attribute,
    coalesce(adjuster_id is not null and not is_adjuster_found, false) as is_adjuster_not_found,
    coalesce(reported_date < loss_date, false) as is_reported_before_loss,
    coalesce(closed_date < reported_date, false) as is_closed_before_reported,
    coalesce(
        claim_status not in ('REPORTED', 'OPEN', 'IN_REVIEW', 'CLOSED', 'REOPENED'), false
    ) as is_invalid_claim_status,
    coalesce(
        (claim_status = 'CLOSED' and closed_date is null)
        or (claim_status in ('REPORTED', 'OPEN', 'IN_REVIEW', 'REOPENED') and closed_date is not null),
        false
    ) as is_closure_inconsistent,
    coalesce(
        claim_status in ('OPEN', 'IN_REVIEW', 'REOPENED') and adjuster_id is null, false
    ) as is_open_claim_unassigned,
    coalesce(
        claim_status = 'CLOSED' and outstanding_reserve_from_ledger > 0, false
    ) as is_closed_with_outstanding_reserve,
    coalesce(reporting_lag_days > {{ var('late_report_threshold_days') }}, false) as is_late_reported,
    coalesce(
        claim_status in ('REPORTED', 'OPEN', 'IN_REVIEW', 'CLOSED', 'REOPENED')
        and history_latest_status is not null
        and claim_status != history_latest_status,
        false
    ) as is_status_history_mismatch
from joined
