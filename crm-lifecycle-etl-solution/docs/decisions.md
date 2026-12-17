# Decisions, trade-offs and next steps

- **Deterministic date:** all temporal logic accepts `--as-of`; default is the brief's 2026-11-16. No system-clock dependency.
- **Deduplication:** email is trimmed/lower-cased. First valid source row is canonical; duplicate IDs map to that ID before child processing. Duplicate lead rows are represented in rejects as `duplicate_email_merged_to_<canonical>`, rather than silently discarded.
- **Reject policy:** missing/invalid lead email or created date makes the lead unusable. Child records with unknown parents, invalid dates/types/amounts, future activities, or repeated IDs are quarantined with raw payload and reason. Invalid phone is nulled rather than rejecting a lead because it is not the relationship key. Blank company size is allowed and treated as non-enterprise.
- **Country:** common aliases/codes in the supplied data are canonicalized; unknown values are title-cased, not guessed.
- **Date parsing:** supports the three formats documented in the data dictionary. Slash dates are interpreted day-first, consistent with the stated DD/MM/YYYY format.
- **Warehouse/idempotency:** SQLite tables are rebuilt transactionally from the full extract on each run. This makes reruns deterministic and avoids duplicate rows. For larger production volumes, replace full rebuild with staging + merge/upsert keyed by source IDs.
- **Historical rules:** each lifecycle row records `as_of_date` and `rule_version`. This starter produces a current-state table; preserve immutable daily snapshots and versioned rule configuration before deploying threshold changes, so new rules affect only future snapshots.
- **CLV limitation:** order amount is an observed order-value proxy. The assignment has no margin, invoice, churn or renewal payment history, so it is not defensible to label it true lifetime value.
- **Data privacy:** source extracts are included for a private submission as instructed. Do not make the repository public.

## Production operation

Schedule the command nightly after CRM export delivery. Write to a staging database/path, validate required files and schema, run transforms/tests, then atomically publish the warehouse and queues. Alert on missing/late inputs, schema drift, non-zero rejects above a baseline, unusual row-count deltas, duplicate/orphan spikes, null key rates, empty queues, or failed referential-integrity checks. Retain run ID, input checksums, as-of date, rule version, row counts and logs. Make retries safe by writing a run to a fresh staging location and swapping only after checks pass.

A threshold change (e.g. SQL 60→70) should be a new versioned rule configuration, not an edit that overwrites past snapshots. Record effective date, approver and expected impact; compare old/new classifications on a shadow run, obtain sign-off, then activate the new version for the next snapshot.

## Further improvements

Incremental CDC/updated-at ingestion, formal schema contracts, country/phone libraries, configurable rules, account-level rollups, activity deduplication based on business event keys, richer value model, monitoring dashboards, and daily lifecycle snapshots.
