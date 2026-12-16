-- Grain: one row per extracted reserve transaction record (source_record_id).
-- Validates reserve transactions and computes the running case reserve balance
-- per claim from the transaction ledger.
--
-- Accounting convention: each transaction amount is a signed change to the
-- outstanding case reserve. The outstanding reserve at any point is the sum of
-- all valid changes up to that point. Payments do not erode reserves
-- automatically; reserve changes are recorded explicitly.

with reserves as (
    select
        source_record_id,
        reserve_transaction_id,
        claim_id,
        transaction_type,
        reserve_category,
        amount,
        transaction_ts,
        transaction_date,
        source_system,
        batch_id,
        extracted_at
    from {{ ref('stg_claim_reserve_transactions') }}
),

known_claims as (
    select distinct claim_id
    from {{ ref('stg_claims') }}
    where claim_id is not null
),

validated as (
    select
        reserves.*,
        row_number() over (
            partition by reserves.reserve_transaction_id
            order by reserves.extracted_at, reserves.source_record_id
        ) as reserve_record_rank,
        known_claims.claim_id is not null as is_claim_found,
        case
            when reserves.transaction_type is null or reserves.amount is null then true
            when reserves.transaction_type in ('INITIAL', 'INCREASE', 'REOPEN') then reserves.amount <= 0
            when reserves.transaction_type = 'DECREASE' then reserves.amount >= 0
            when reserves.transaction_type = 'CLOSE' then reserves.amount > 0
            else true
        end as is_invalid_reserve_transaction
    from reserves
    left join known_claims
        on reserves.claim_id = known_claims.claim_id
),

flagged as (
    select
        *,
        coalesce(reserve_transaction_id is not null and reserve_record_rank > 1, false)
            as is_duplicate_reserve_record,
        coalesce(claim_id is not null and not is_claim_found, false) or claim_id is null
            as is_orphaned_reserve_transaction
    from validated
),

ledger as (
    -- only structurally valid, first-seen transactions post to the ledger
    select
        source_record_id,
        sum(amount) over (
            partition by claim_id
            order by transaction_ts, reserve_transaction_id
            rows between unbounded preceding and current row
        ) as running_reserve_balance
    from flagged
    where
        not is_invalid_reserve_transaction
        and not is_duplicate_reserve_record
        and claim_id is not null
),

ledger_with_prior as (
    select
        ledger.source_record_id,
        ledger.running_reserve_balance,
        coalesce(
            lag(ledger.running_reserve_balance) over (
                partition by flagged.claim_id
                order by flagged.transaction_ts, flagged.reserve_transaction_id
            ),
            0
        ) as prior_reserve_balance
    from ledger
    inner join flagged
        on ledger.source_record_id = flagged.source_record_id
)

select
    flagged.source_record_id,
    flagged.reserve_transaction_id,
    flagged.reserve_transaction_id as natural_key,
    flagged.claim_id,
    cast(null as string) as policy_id,
    flagged.transaction_type,
    flagged.reserve_category,
    flagged.amount,
    flagged.transaction_ts,
    flagged.transaction_date,
    flagged.source_system,
    flagged.batch_id,
    flagged.extracted_at,
    flagged.reserve_record_rank,
    ledger_with_prior.running_reserve_balance,
    ledger_with_prior.prior_reserve_balance,
    ledger_with_prior.source_record_id is not null as is_posted_to_ledger,
    flagged.is_invalid_reserve_transaction,
    flagged.is_duplicate_reserve_record,
    flagged.is_orphaned_reserve_transaction,
    -- flag only the transaction that moves the balance from >= 0 to < 0
    coalesce(
        ledger_with_prior.running_reserve_balance < 0 and ledger_with_prior.prior_reserve_balance >= 0,
        false
    ) as is_negative_balance_transition
from flagged
left join ledger_with_prior
    on flagged.source_record_id = ledger_with_prior.source_record_id
