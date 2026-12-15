VENV      := .venv
PYTHON    := /share/apps/python/3.11.13/bin/python3.11
PIP       := $(VENV)/bin/pip
PYEXEC    := LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:$$LD_LIBRARY_PATH $(VENV)/bin/python

.PHONY: venv install check run clean

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install --upgrade pip
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install -r requirements.txt

check:
	$(PYEXEC) -c "\
from utilities.api_schema import UserQuery, ChatResponse, Error; \
from utilities.artifact_manager import artifact_manager; \
from utilities.tools_result_parsing import parse_citations; \
print('utilities OK'); \
"

run:
	bash run_server.sh

run-tools:
	@echo "Starting local MCP tool servers..."
	@echo "  Characterization -> port 8100"
	bash -c 'cd ../Characterization-tool && bash run_server.sh --transport streamable-http --port 8100 &'
	@echo "  Modeling         -> port 8101"
	bash -c 'cd ../Modeling-tool && bash run_server.sh --transport streamable-http --port 8101 &'
	@echo "  RAG              -> port 8102"
	bash -c 'cd ../rag-tool && bash run_server.sh --transport streamable-http --port 8102 &'
	@echo "All tool servers starting in background."

stop-tools:
	pkill -f "mcp_server.py" || true

clean:
	rm -rf $(VENV) __pycache__ agents/__pycache__ utilities/__pycache__ logs/
