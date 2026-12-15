import os

# SIP MVP backend API base URL
API_BASE_URL = os.environ.get("SIP_API_URL", "http://localhost:8200").rstrip("/")

# Request timeout in seconds. A single agent turn can fan out to several MCP
# tool calls plus a code-interpreter session, so this is deliberately generous.
API_TIMEOUT = float(os.environ.get("SIP_API_TIMEOUT", "300.0"))
