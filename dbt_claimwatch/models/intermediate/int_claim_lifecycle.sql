-- Grain: one row per claim_id present in the status history.
-- Summarizes the status event stream: closures, reopenings, and latest status.

with status_events as (
    select
        status_history_id,
        claim_id,
        status,
        status_effective_ts,
        row_number() over (
            partition by status_history_id
            order by extracted_at, source_record_id
        ) as event_record_rank
    from {{ ref('stg_claim_status_history') }}
    where claim_id is not null
),

deduplicated_events as (
    select
        status_history_id,
        claim_id,
        status,
        status_effective_ts
    from status_events
    where event_record_rank = 1
),

sequenced as (
    select
        claim_id,
        status,
        status_effective_ts,
        row_number() over (
            partition by claim_id order by status_effective_ts, status_history_id
        ) as event_sequence,
        lag(status) over (
            partition by claim_id order by status_effective_ts, status_history_id
        ) as previous_status,
        lead(status_effective_ts) over (
            partition by claim_id order by status_effective_ts, status_history_id
        ) as next_status_effective_ts
    from deduplicated_events
),

summarized as (
    select
        claim_id,
        count(*) as status_event_count,
        min(case when status = 'REPORTED' then status_effective_ts end) as first_reported_ts,
        min(case when status = 'OPEN' then status_effective_ts end) as first_opened_ts,
        min(case when status = 'CLOSED' then status_effective_ts end) as first_closed_ts,
        max(case when status = 'CLOSED' then status_effective_ts end) as last_closed_ts,
        sum(case when status = 'CLOSED' then 1 else 0 end) as close_event_count,
        sum(case when status = 'REOPENED' and previous_status = 'CLOSED' then 1 else 0 end) as reopen_count,
        -- the event with no successor is the current status
        max(case when next_status_effective_ts is null then status end) as latest_status,
        max(status_effective_ts) as latest_status_ts
    from sequenced
    group by claim_id
)

select
    claim_id,
    status_event_count,
    first_reported_ts,
    first_opened_ts,
    first_closed_ts,
    last_closed_ts,
    close_event_count,
    reopen_count,
    reopen_count > 0 as was_reopened,
    latest_status,
    latest_status_ts
from summarized
