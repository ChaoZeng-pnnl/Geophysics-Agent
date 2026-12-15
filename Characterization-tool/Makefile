VENV      := .venv
PYTHON    := /share/apps/python/3.11.13/bin/python3.11
PIP       := $(VENV)/bin/pip
PYEXEC    := LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:$$LD_LIBRARY_PATH $(VENV)/bin/python
IMAGE     := sip-characterization-mcp

.PHONY: venv install test run docker-build docker-run clean

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install --upgrade pip
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install -r requirements.txt

test:
	$(PYEXEC) -c "\
from src.schema import *; \
from tools.sip_loader import load_sip_dataset; \
from tools.sip_qc import run_kk_check; \
from tools.sip_fitting import fit_cole_cole_model, auto_select_cole_cole_model; \
from tools.sip_features import extract_sip_features; \
from mcp_server import mcp_app; \
print('All imports OK')"

run:
	bash run_server.sh

docker-build:
	docker build -t $(IMAGE) .

docker-run:
	docker run --rm -p 8100:8100 \
		-v /path/to/sip/data:/data:ro \
		--env SIP_DATA_ROOT=/data \
		$(IMAGE)

clean:
	rm -rf $(VENV) __pycache__ src/__pycache__ src/drt/__pycache__ tools/__pycache__
