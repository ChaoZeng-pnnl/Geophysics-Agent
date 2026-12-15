VENV        := .venv
PYTHON_MOD  := python/3.11.13
REQUIREMENTS := requirements.txt
SERVER_PORT := 8102
SERVER_PATH := /mcp

.PHONY: help venv install run clean

help:
	@echo "Targets:"
	@echo "  venv    - Create .venv with Python 3.11 (requires: module load $(PYTHON_MOD))"
	@echo "  install - Install/refresh dependencies into existing .venv"
	@echo "  run     - Start the MCP server (HTTP, port $(SERVER_PORT), path $(SERVER_PATH))"
	@echo "  clean   - Remove the .venv"

venv:
	module load $(PYTHON_MOD) && python3 -m venv $(VENV)
	module load $(PYTHON_MOD) && $(VENV)/bin/pip install -r $(REQUIREMENTS)
	@echo "Done. Activate with: source $(VENV)/bin/activate (after: module load $(PYTHON_MOD))"

install:
	module load $(PYTHON_MOD) && $(VENV)/bin/pip install -r $(REQUIREMENTS)

run:
	@test -x $(VENV)/bin/python || { echo "ERROR: run 'make venv' first"; exit 1; }
	module load $(PYTHON_MOD) && \
	  $(VENV)/bin/fastmcp run mcp_server.py:mcp_app \
	    --transport http --port $(SERVER_PORT) --path $(SERVER_PATH)

clean:
	rm -rf $(VENV)
