# Furnishka CRM Lifecycle ETL

A small, reproducible Python + SQLite implementation of the CRM lifecycle assignment. It cleans five CRM extracts, quarantines unusable rows, deduplicates contacts, scores engagement, assigns one lifecycle stage/team, loads relational tables and exports team work queues.

## Run

Requires Python 3.9+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m src.pipeline --as-of 2026-11-16
python -m unittest discover -s tests -v
```

The `--as-of` argument is intentionally explicit; use the assignment date for reproducibility. The pipeline defaults to `2026-11-16`.

## Baseline run (supplied extracts)

The reproducible run produces **240 classified leads** from 259 lead rows, merges 10 duplicate-email records, and records 43 rejects across all five entities (including duplicate merge audit rows). It retains 942 activities, 99 opportunities, 66 orders and 81 tickets. See `output/run_summary.json` for exact counts.

## Outputs

- `warehouse/crm_warehouse.sqlite`: relational warehouse (`leads`, `activities`, `opportunities`, `orders`, `tickets`, `lead_lifecycle`).
- `output/lead_lifecycle.csv`: one row per clean lead with score, stage, team, priority and explanation.
- `output/queues/*.csv`: one queue per team, including empty queues.
- `output/rejects.csv`: record-level quarantine with entity, ID, reason and raw payload.
- `output/run_summary.json`: extracted/clean/rejected counts and run date.

The warehouse is rebuilt from the full source extracts on each run. This is deliberately simple and idempotent for the assignment-sized data; no duplicate rows accumulate across reruns.

## Project map

```text
data/raw/       input extracts supplied with the assignment
src/pipeline.py extraction, cleaning, scoring, routing, warehouse load and exports
tests/          cleaning and integration tests
docs/           lifecycle design and decision log
sql/            five requested analytics queries and observed results
output/         generated queues, rejects, lifecycle and run summary
warehouse/      generated SQLite database
```

## Lifecycle choices

See [`docs/lifecycle_design.md`](docs/lifecycle_design.md) for stage definitions, ownership, precedence, score weights and assumptions. See [`docs/decisions.md`](docs/decisions.md) for data quality policy and production operations.

## Analytics

Run `sqlite3 warehouse/crm_warehouse.sqlite < sql/analytics.sql` or open the database with any SQLite client. The SQL file includes the five requested analyses and results for the supplied data.

## Data handling

The extracts are synthetic but the assignment explicitly requires a private repository. Keep this repository private, do not publish the data or solution publicly, and do not commit credentials.

