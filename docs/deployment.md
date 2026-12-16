# Deployment: running ClaimWatch on BigQuery

BigQuery is the primary target. Every command below is implemented, but
**this project has not yet been executed against a live BigQuery project.**
What was verified without cloud access:

* `scripts/load_bigquery.py --dry-run` validates the Parquet files and prints
  the load plan (tables, write disposition, partitioning, clustering);
* `dbt parse` succeeds with the BigQuery `dev` target selected;
* the full pipeline, including all dbt tests, runs on DuckDB from the same
  models.

Not verified: `dbt compile` against BigQuery needs credentials, so the
BigQuery-specific SQL paths (`NUMERIC`, `APPROX_QUANTILES`, `merge`,
`partition_by`, `cluster_by`, chosen by `target.type` in macros and model
configs) have never been compiled or run. Expect to fix small dialect issues
on the first BigQuery run, and record them in `docs/code_review.md`.

## 1. Prerequisites

* A Google Cloud project with the BigQuery API enabled and billing set up.
* The [gcloud CLI](https://cloud.google.com/sdk/docs/install).
* Python 3.11+ and `make install` completed.
* IAM for the identity that runs the pipeline:
  * `roles/bigquery.jobUser` on the project (to run load and query jobs);
  * `roles/bigquery.dataEditor` on the ClaimWatch datasets, or on the project
    if dbt and the loader should create the datasets themselves.

## 2. Authenticate (no key files)

ClaimWatch uses Application Default Credentials only. It never reads a
service account key file, and none should be created for it.

```bash
gcloud auth application-default login
```

```bash
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

In GitHub Actions, the `bigquery-integration` workflow authenticates with
Workload Identity Federation (see [CI](#6-ci-on-bigquery)).

## 3. Configure

```bash
cp .env.example .env
```

Edit `.env`:

| Variable | Purpose | Default |
|---|---|---|
| `CLAIMWATCH_GCP_PROJECT` | Project for load jobs, dbt, and the dashboard | required |
| `CLAIMWATCH_BQ_LOCATION` | Dataset location | `US` |
| `CLAIMWATCH_RAW_DATASET` | Dataset for the raw tables | `claimwatch_raw` |
| `CLAIMWATCH_DBT_DATASET` | dbt target dataset; layer datasets get suffixes (`_staging`, `_marts`, ...) | `claimwatch_dev` |
| `CLAIMWATCH_DBT_TARGET` | `dev` or `ci` for BigQuery, `local` for DuckDB | `local` |
| `CLAIMWATCH_BQ_MAX_BYTES_BILLED` | Per-query byte cap for dbt | `10000000000` (10 GB) |
| `CLAIMWATCH_DASHBOARD_BACKEND` | `bigquery` to point the dashboard at BigQuery | `duckdb` |

`.env` is git-ignored. The Makefile reads it automatically.

## 4. Load and build

```bash
make data PROFILE=dev
```

Preview the load first. This sends nothing to BigQuery:

```bash
.venv/bin/python scripts/load_bigquery.py --profile dev --dry-run
```

The loader does not create datasets unless asked. Create the raw dataset on
the first run:

```bash
.venv/bin/python scripts/load_bigquery.py --profile dev --create-dataset
```

Later runs (truncate and reload, so reruns never duplicate rows):

```bash
make ingest-bigquery PROFILE=dev
```

Build and test with dbt. dbt creates its own layer datasets:

```bash
make build TARGET=dev
```

Score detection against the manifest, reading exceptions from BigQuery:

```bash
make evaluate PROFILE=dev TARGET=dev
```

Point the dashboard at BigQuery:

```bash
CLAIMWATCH_DASHBOARD_BACKEND=bigquery make dashboard
```

## 5. What gets created

| Dataset | Contents |
|---|---|
| `claimwatch_raw` | 8 raw tables. Claims, payments, reserves, and status history are partitioned by `MONTH(_extracted_at)` and clustered by `claim_id`. |
| `claimwatch_dev_reference` | 3 seed tables |
| `claimwatch_dev_staging` | 8 views |
| `claimwatch_dev_intermediate` | 8 tables |
| `claimwatch_dev_marts` | 5 dimensions, 3 facts (`fct_claim_payments` incremental, merge on `payment_id`) |
| `claimwatch_dev_reporting` | 5 reporting marts |
| `claimwatch_dev_data_quality` | 4 data quality marts |
| `claimwatch_dev_dbt_test__audit` | only if tests are run with `--store-failures` |

## 6. CI on BigQuery

`.github/workflows/integration.yml` runs on manual dispatch only and is skipped
unless these **repository variables** are set (they are identifiers, not
secrets):

| Variable | Example |
|---|---|
| `CLAIMWATCH_GCP_PROJECT` | `my-project` |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `projects/123456789/locations/global/workloadIdentityPools/github/providers/github` |
| `GCP_SERVICE_ACCOUNT` | `claimwatch-ci@my-project.iam.gserviceaccount.com` |
| `CLAIMWATCH_BQ_LOCATION` | `US` (optional) |

The service account needs the roles in step 1, and the workload identity pool
must trust this repository. The workflow loads the small `ci` profile into
`claimwatch_ci_raw`, builds into `claimwatch_ci_*`, evaluates detection, and
uploads the results. Pass `create_raw_dataset: true` on the first run.

## 7. Cost

The `full` profile's raw Parquet files total about 14 MB; the `ci` profile's
total under 1 MB. Data at this size falls within BigQuery's free tier for
storage and queries in most accounts, but check your own billing terms before
running; this project makes no cost guarantee. Safeguards:

* `maximum_bytes_billed` on both BigQuery dbt targets (default 10 GB per
  query, 2 GB in the CI workflow) makes any runaway query fail instead of
  billing;
* the loader never creates a dataset without `--create-dataset`;
* the integration workflow never runs on a schedule or on push.

## 8. Tear down

Delete the datasets when finished. This is irreversible:

```bash
bq rm -r -f --dataset YOUR_PROJECT_ID:claimwatch_raw
```

Repeat for each `claimwatch_dev_*` dataset listed in step 5.
