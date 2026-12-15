FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY mcp_server.py .
COPY src/ src/
COPY tools/ tools/
# The corrected PHREEQC database lives here, and tools/phreeqc_tools.py points at
# it by default. Leave this out and the container builds clean, starts clean, and
# fails on the first speciation call with a missing-file error naming a path that
# only ever existed on the build host.
COPY database/ database/

ENV PHREEQC_DATABASE=
ENV MODELING_OUTPUT_DIR=/tmp/modeling_outputs

EXPOSE 8101

CMD ["python", "mcp_server.py", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8101"]
