# ClaimWatch developer commands.
#   make demo                 generate, load, build, evaluate (dev profile, local DuckDB)
#   make demo PROFILE=full    the same at full volume
# Variables: PROFILE (full|dev|ci), PYTHON, TARGET (dbt target: local|dev|ci)

-include .env
export

PROFILE ?= $(or $(CLAIMWATCH_PROFILE),dev)
TARGET ?= $(or $(CLAIMWATCH_DBT_TARGET),local)
VENV ?= .venv
PYTHON ?= $(VENV)/bin/python
BIN := $(dir $(PYTHON))
DBT_DIR := dbt_claimwatch
DBT := cd $(DBT_DIR) && DBT_PROFILES_DIR=. CLAIMWATCH_DBT_TARGET=$(TARGET) "$(abspath $(BIN))/dbt"

# Absolute path so dbt, the loaders, and the dashboard agree regardless of cwd.
CLAIMWATCH_DUCKDB_PATH ?= $(CURDIR)/data/warehouse/claimwatch.duckdb
CLAIMWATCH_PROFILE := $(PROFILE)
EVAL_BACKEND := $(if $(filter local,$(TARGET)),duckdb,bigquery)

.DEFAULT_GOAL := help
.PHONY: help install generate inject data ingest ingest-bigquery deps build build-incremental \
        test test-python test-dbt lint format evaluate docs docs-serve dashboard demo clean

help:  ## Show available targets
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install:  ## Create .venv and install all extras (requires Python 3.11+)
	python3 -m venv $(VENV)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dbt,bigquery,dashboard,dev]"
	$(DBT) deps

generate:  ## Generate the clean synthetic baseline (PROFILE)
	$(PYTHON) scripts/generate_data.py --profile $(PROFILE)

inject:  ## Inject defects into the baseline and write the manifest (PROFILE)
	$(PYTHON) scripts/inject_defects.py --profile $(PROFILE)

data: generate inject  ## Generate and inject

ingest:  ## Load raw Parquet into the local DuckDB warehouse (PROFILE)
	$(PYTHON) scripts/load_duckdb.py --profile $(PROFILE) --database "$(CLAIMWATCH_DUCKDB_PATH)"

ingest-bigquery:  ## Load raw Parquet into BigQuery (needs CLAIMWATCH_GCP_PROJECT and ADC)
	$(PYTHON) scripts/load_bigquery.py --profile $(PROFILE)

deps:  ## Install dbt packages
	$(DBT) deps

build: deps  ## dbt build (seeds, models, data tests, unit tests) on TARGET, full refresh
	$(DBT) build --full-refresh

build-incremental:  ## dbt build that processes fct_claim_payments incrementally
	$(DBT) build

test: test-python test-dbt  ## Python tests and dbt tests

test-python:  ## pytest
	$(BIN)pytest

test-dbt:  ## dbt data tests and unit tests against the built warehouse
	$(DBT) test

lint: deps  ## ruff, sqlfluff
	$(BIN)ruff check .
	$(BIN)ruff format --check .
	CLAIMWATCH_DUCKDB_PATH=:memory: $(BIN)sqlfluff lint $(DBT_DIR)/models $(DBT_DIR)/tests

format: deps  ## Apply ruff formatting and sqlfluff layout fixes
	$(BIN)ruff format .
	$(BIN)ruff check --fix .
	CLAIMWATCH_DUCKDB_PATH=:memory: $(BIN)sqlfluff fix $(DBT_DIR)/models $(DBT_DIR)/tests

evaluate:  ## Score detected exceptions against the defect manifest (PROFILE)
	$(PYTHON) scripts/evaluate_detection.py --profile $(PROFILE) --backend $(EVAL_BACKEND) \
		--database "$(CLAIMWATCH_DUCKDB_PATH)" --min-recall 0.99

docs:  ## Generate dbt docs (catalog, lineage) and regenerate docs/data_dictionary.md
	$(DBT) docs generate
	$(PYTHON) scripts/build_data_dictionary.py

docs-serve: docs  ## Serve dbt docs on http://localhost:8080
	$(DBT) docs serve --port 8080

dashboard:  ## Run the Streamlit dashboard against the built marts
	$(BIN)streamlit run dashboard/app.py

demo: data ingest build evaluate  ## End-to-end local pipeline for PROFILE

clean:  ## Remove generated data, the local warehouse, and dbt artifacts
	rm -rf data/generated data/warehouse $(DBT_DIR)/target $(DBT_DIR)/dbt_packages $(DBT_DIR)/logs
