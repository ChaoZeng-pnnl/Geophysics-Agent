"""
User-facing error messages for the SIP MVP frontend.
"""
import logging

logger = logging.getLogger(__name__)

KNOWN_ERRORS = {
    "connection_error": {
        "title": "Can't reach the server",
        "message": "Unable to reach the SIP Agent API. Check that the backend is running and SIP_API_URL points at it (default http://localhost:8200).",
    },
    "timeout": {
        "title": "Request timed out",
        "message": "The agent took too long to answer, so the reply was lost — the "
                   "analysis itself may well have finished. Ask again, narrow the "
                   "question, or raise SIP_API_TIMEOUT if it keeps happening.",
    },
    "too many steps": {
        "title": "Agent hit its step limit",
        "message": "The agent ran out of steps before finishing. Ask a narrower question, or break it into smaller parts.",
    },
    "server_error": {
        "title": "Server error",
        "message": "The backend returned an unexpected error. Check server logs for details.",
    },
}

DEFAULT_ERROR = {
    "title": "Something went wrong",
    "message": "An unexpected error occurred. Please try again.",
}


# Checked before the generic matches: a timeout arrives as a connection error
# with the word "timeout" nowhere in its code, so first-match ordering alone
# labelled "did not answer within 300s" as "Can't reach the server".
_TIMEOUT_MARKERS = ("did not answer within", "timed out", "timeout", "read timed out")


def get_user_error_message(error_code: str, raw_message: str = "", details: str = None) -> dict:
    search_text = f"{error_code} {raw_message} {details or ''}".lower()
    if any(marker in search_text for marker in _TIMEOUT_MARKERS):
        return {**KNOWN_ERRORS["timeout"], "raw_message": raw_message, "details": details}
    for key, info in KNOWN_ERRORS.items():
        if key in search_text:
            return {**info, "raw_message": raw_message, "details": details}
    logger.error("Unhandled error: code=%s message=%s details=%s", error_code, raw_message, details)
    return {**DEFAULT_ERROR, "raw_message": raw_message, "details": details}
