FROM python:3.11-slim

WORKDIR /app

# Install Python dependencies first (layer-cache friendly)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY mcp_server.py .
COPY src/ src/
COPY tools/ tools/

# Configuration is injected at runtime (SIP_PROCESSED_URI, SIP_OUTPUT_DIR)
# via the task definition; nothing about the data location is baked in.

EXPOSE 8100

CMD ["python", "mcp_server.py", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8100"]
