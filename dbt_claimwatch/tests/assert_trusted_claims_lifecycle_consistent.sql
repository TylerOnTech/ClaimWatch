-- Closed trusted claims have a closed_date and settlement duration; open ones
-- have neither; open claim age is only populated for open claims.
select
    claim_id,
    claim_status,
    closed_date,
    settlement_days,
    open_claim_age_days
from {{ ref('fct_claims') }}
where
    (is_closed and (closed_date is null or settlement_days is null or settlement_days < 0))
    or (is_open and (closed_date is not null or settlement_days is not null))
    or (is_open and open_claim_age_days is null)
    or (is_closed and open_claim_age_days is not null)
    or is_open = is_closed
