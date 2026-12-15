VENV      := .venv
PYTHON    := /share/apps/python/3.11.13/bin/python3.11
PIP       := $(VENV)/bin/pip
PYEXEC    := LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:$$LD_LIBRARY_PATH $(VENV)/bin/python
IMAGE     := sip-modeling-mcp

.PHONY: venv install test run docker-build docker-run clean

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install --upgrade pip
	LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib $(PIP) install -r requirements.txt

test:
	$(PYEXEC) -c "\
from src.schema import *; \
from tools.phreeqc_tools import run_phreeqc_speciation, simulate_equilibrium_precipitation; \
from tools.openpnm_tools import build_pore_network, estimate_sip_parameters, simulate_mineral_precipitation_effect; \
from tools.sip_mechanistic import interpret_sip_mechanism; \
from mcp_server import mcp_app; \
print('All imports OK')"

run:
	bash run_server.sh

docker-build:
	docker build -t $(IMAGE) .

docker-run:
	docker run --rm -p 8101:8101 \
		--env PHREEQC_DATABASE= \
		--env MODELING_OUTPUT_DIR=/tmp/modeling_outputs \
		$(IMAGE)

clean:
	rm -rf $(VENV) __pycache__ src/__pycache__ tools/__pycache__
