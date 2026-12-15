VENV         := .venv
PYTHON_MOD   := python/3.11.13
REQUIREMENTS := requirements.txt
IMAGE        := sip-etl-lambda

.PHONY: help venv install test ingest build clean

help:
	@echo "Targets:"
	@echo "  venv    - Create .venv with Python 3.11 (requires: module load $(PYTHON_MOD))"
	@echo "  install - Install/refresh dependencies into existing .venv"
	@echo "  test    - Run the test suite"
	@echo "  ingest  - Ingest files locally: make ingest FILES='a.csv b.csv' OUT=/tmp/processed"
	@echo "  build   - Build the Lambda container image"
	@echo "  clean   - Remove the .venv"

venv:
	module load $(PYTHON_MOD) && python3 -m venv $(VENV)
	module load $(PYTHON_MOD) && $(VENV)/bin/pip install -r $(REQUIREMENTS) pytest

install:
	module load $(PYTHON_MOD) && $(VENV)/bin/pip install -r $(REQUIREMENTS) pytest

test:
	$(VENV)/bin/python -m pytest tests -q

ingest:
	$(VENV)/bin/python -m etl.cli $(FILES) --out $(OUT) -v

build:
	docker build -t $(IMAGE) .

clean:
	rm -rf $(VENV)
