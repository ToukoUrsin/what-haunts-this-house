################################################################################
# What Haunts This House — Makefile
################################################################################

PYTHON := python3
DB     := data/haunts.db
SAMPLE := data/sample_homes.csv
NUMBERS := data/numbers.json
PORT   ?= 8080

.PHONY: fetch data sample numbers test serve check-honesty built

## Fetch every public layer into data/raw/ (about 10 GB with the address database)
fetch:
	bash scripts/fetch_all.sh

## Build data/haunts.db from data/raw/
data:
	$(PYTHON) scripts/build_db.py

## Generate data/sample_homes.csv from NAD (requires 7z)
## Usage: make sample
## (Reads nad.zip via 7z and pipes CSV to sample_homes.py)
sample:
	@if ! command -v 7z >/dev/null 2>&1; then \
		echo "ERROR: 7z not found. Install p7zip-full."; exit 1; fi
	7z e -so data/raw/nad.zip 'TXT/*.txt' | $(PYTHON) scripts/sample_homes.py --scope addresses

## Generate data/numbers.json (requires both DB and sample_homes.csv)
numbers: $(DB) $(SAMPLE)
	$(PYTHON) scripts/build_numbers.py

## Quick numbers (first 200 homes only)
numbers-quick: $(DB) $(SAMPLE)
	$(PYTHON) scripts/build_numbers.py --quick

## static/built.html from .kiro/ and README (How it was built page)
built:
	$(PYTHON) scripts/build_built_page.py

## Run test suite
test:
	$(PYTHON) -m pytest tests/ -v

## Run honesty gate
check-honesty:
	$(PYTHON) scripts/check_honesty.py

## Check live site numbers against data/sample_homes.csv (default: hk-kiroween.fly.dev)
check-live:
	$(PYTHON) scripts/check_live.py

## Serve locally
serve: $(DB)
	$(PYTHON) server/server.py --port $(PORT)
