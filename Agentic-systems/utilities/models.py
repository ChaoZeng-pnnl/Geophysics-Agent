"""LLM model setup — AWS Bedrock via ChatBedrockConverse (Converse API).

ChatBedrockConverse uses the Bedrock Converse API which has first-class tool
use support. ChatBedrock (invoke_model) serialises tool calls as XML text in
the content field, which breaks create_react_agent's tool-call detection.
"""

import logging
import os
import threading
import time

import boto3
from langchain_aws import ChatBedrockConverse

logger = logging.getLogger(__name__)


def _build_client():
    return boto3.client(
        "bedrock-runtime",
        region_name=os.getenv("AWS_REGION", "us-west-2"),
    )


def _build_model() -> ChatBedrockConverse:
    bedrock_client = _build_client()
    model_id = os.getenv("LLM_MODEL_NAME", "").strip()
    if not model_id:
        raise RuntimeError(
            "LLM_MODEL_NAME is not set. It must name a Bedrock model or inference "
            "profile this account can call (e.g. us.anthropic.claude-sonnet-5-5). "
            "There is deliberately no default: the previous one, "
            "us.anthropic.claude-sonnet-4-20250514-v1:0, reached end of life while "
            "nothing in the task definition pinned a model, so every deployed query "
            "failed with ResourceNotFoundException at the Converse call. Confirm the "
            "id with 'aws bedrock list-inference-profiles --region <region>'."
        )

    kwargs: dict = {
        "model": model_id,
        "client": bedrock_client,
        "max_tokens": int(os.getenv("MODEL_MAX_TOKENS", "4096")),
    }

    # Claude 5.x rejects temperature, top_p and top_k with HTTP 400 — reasoning
    # depth is set through effort instead, and there is no sampling knob left to
    # turn down. So temperature is sent only when MODEL_TEMPERATURE holds a
    # value, which keeps it usable for older models without 400-ing the current
    # ones. Leave it empty for any Claude 5 model.
    temperature = os.getenv("MODEL_TEMPERATURE", "").strip()
    if temperature:
        kwargs["temperature"] = float(temperature)

    return ChatBedrockConverse(**kwargs)


# Module-level singleton. .env must be loaded before this module is imported.
geophysics_model: ChatBedrockConverse = _build_model()


# Connections left idle for minutes are dropped silently by the network path, and
# the first model call sent on one waits its whole 60 s read timeout before the
# retry gets through. Idle test 2026-11-10: a question asked after 10 idle
# minutes sat 63 s before the agent's first step, twice out of twice, against no
# delay when asked straight after another. The sandbox client had the same fault
# (utilities/sandbox_tools.py). So the model's client is replaced when it has not
# been used for this long.
MODEL_CLIENT_IDLE_REFRESH_S = int(os.getenv("MODEL_CLIENT_IDLE_REFRESH", "60"))
_last_used_at: float | None = None
_last_used_lock = threading.Lock()


def mark_model_used() -> None:
    """Note that the model client was in use just now (call when a request ends)."""
    global _last_used_at
    with _last_used_lock:
        _last_used_at = time.monotonic()


def refresh_model_client_if_idle() -> bool:
    """Give the model fresh connections if it sat idle. Call when a request starts.

    Returns True when the client was replaced.
    """
    global _last_used_at
    with _last_used_lock:
        now = time.monotonic()
        idle = None if _last_used_at is None else now - _last_used_at
        _last_used_at = now
        if idle is None or idle <= MODEL_CLIENT_IDLE_REFRESH_S:
            return False
        geophysics_model.client = _build_client()
        logger.info("model client rebuilt (idle %.0f s)", idle)
        return True
