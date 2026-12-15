import os 
from pathlib import Path
import base64
import binascii
import json
import re
from typing import Literal
import threading
import logging
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ReadTimeoutError
from langchain_core.tools import tool

from utilities.api_schema import Image
from utilities.artifact_manager import artifact_manager

logger = logging.getLogger(__name__)

AWS_REGION = os.getenv("AWS_REGION", "us-west-2")
CODE_INTERPRETER_ID = os.getenv("CODE_INTERPRETER_ID", "aws.codeinterpreter.v1")
SESSION_TIMEOUT = int(os.getenv("CODE_INTERPRETER_SESSION_TIMEOUT", "900"))

# A hung sandbox session used to cost ~5 minutes per call: botocore's default
# 60 s read timeout times its 4 automatic retries, all against the same hung
# session (2026-11-10, two analysis_engine calls, one 11.5 min turn). Wait once,
# then reset the session and say so; re-running sandbox code is the agent's call,
# not the transport's.
SANDBOX_READ_TIMEOUT_S = int(os.getenv("CODE_INTERPRETER_READ_TIMEOUT", "90"))

_session = boto3.Session(
    region_name=AWS_REGION
)


def _make_client():
    return _session.client(
        'bedrock-agentcore',
        config=Config(read_timeout=SANDBOX_READ_TIMEOUT_S, connect_timeout=10,
                      retries={"mode": "standard", "total_max_attempts": 1}),
    )


_client = _make_client()

# Pooled connections that sat idle are dropped silently by the network path, and
# the next request sent on one waits the whole read timeout (retries are off, see
# above). Every 90 s "sandbox did not answer" in the 2026-11-10 demo tests came on
# the first sandbox call after the agent had been idle for minutes; runs straight
# after a deploy or straight after another run never hung, and 16 brand-new
# sessions probed from outside answered their first call in 0.1 s. So a client
# idle for longer than this is replaced before the call, and after any timeout.
CLIENT_IDLE_REFRESH_S = int(os.getenv("CODE_INTERPRETER_IDLE_REFRESH", "60"))
_last_call_at: float | None = None


def _refresh_client(reason: str) -> None:
    global _client
    _client = _make_client()
    logger.info("sandbox client rebuilt (%s)", reason)


def _client_ready_for_call() -> None:
    """Replace the client if its connections have sat idle; note the time of this call."""
    global _last_call_at
    with _session_ids_lock:
        now = time.monotonic()
        idle = None if _last_call_at is None else now - _last_call_at
        _last_call_at = now
        if idle is not None and idle > CLIENT_IDLE_REFRESH_S:
            _refresh_client(f"idle {idle:.0f} s")

_session_ids: dict[tuple[str, str], str] = {}
_session_ids_lock = threading.Lock()
# Sessions that have answered at least once, and so may hold loaded files.
_answered_sessions: set[str] = set()


def _session_name(thread_id: str, sandbox: Literal["analysis", "visualization"]) -> str:
    return f"{thread_id}:{sandbox}"


def _start_session(thread_id: str, sandbox: Literal["analysis", "visualization"]) -> str:
    session = _client.start_code_interpreter_session(
        codeInterpreterIdentifier=CODE_INTERPRETER_ID,
        name=_session_name(thread_id, sandbox),
        sessionTimeoutSeconds=SESSION_TIMEOUT,
    )
    return session["sessionId"]


def _get_or_create_session_id(thread_id: str, sandbox: Literal["analysis", "visualization"]) -> str:
    key = (thread_id, sandbox)
    with _session_ids_lock:
        existing = _session_ids.get(key)
        if existing:
            return existing

    new_id = _start_session(thread_id, sandbox)
    with _session_ids_lock:
        _session_ids[key] = new_id
    return new_id


def _invalidate_session_id(thread_id: str, sandbox: Literal["analysis", "visualization"]) -> None:
    key = (thread_id, sandbox)
    with _session_ids_lock:
        _session_ids.pop(key, None)


# One lock per (thread, sandbox). The agent issues tool calls in parallel, and
# several first calls into a new sandbox each started their own session under
# the same name (no lock covered the start), after which one of them hung for
# the full timeout. Demo test 2026-11-10: four parallel loads, one "did not
# answer within 90 s", Q1 237 s and Q2 153 s. Calls to one sandbox now run one
# at a time, so it has one session and one call in flight.
_call_locks: dict[tuple[str, str], threading.Lock] = {}


def _call_lock(thread_id: str, sandbox: str) -> threading.Lock:
    with _session_ids_lock:
        return _call_locks.setdefault((thread_id, sandbox), threading.Lock())


def _invoke_in_persistent_session(
    thread_id: str,
    sandbox: Literal["analysis", "visualization"],
    operation: str,
    arguments: dict,
) -> tuple[dict, str]:
    with _call_lock(thread_id, sandbox):
        _client_ready_for_call()
        return _invoke_one_at_a_time(thread_id, sandbox, operation, arguments)


def _read_stream(response: dict) -> dict:
    """Read the event stream to its end, so the call is over before the lock is released."""
    if "stream" in response:
        response["stream"] = list(response["stream"])
    return response


def _invoke_one_at_a_time(
    thread_id: str,
    sandbox: Literal["analysis", "visualization"],
    operation: str,
    arguments: dict,
) -> tuple[dict, str]:
    session_id = _get_or_create_session_id(thread_id, sandbox)
    try:
        response = _client.invoke_code_interpreter(
            codeInterpreterIdentifier=CODE_INTERPRETER_ID,
            sessionId=session_id,
            name=operation,
            arguments=arguments,
        )
        response = _read_stream(response)
        _answered_sessions.add(session_id)
        return response, session_id
    except ReadTimeoutError as exc:
        _invalidate_session_id(thread_id, sandbox)
        with _session_ids_lock:
            _refresh_client("read timeout")                    # its connection is suspect
        if session_id not in _answered_sessions:
            # A session that has never answered holds nothing yet, so one retry in
            # another fresh session loses nothing. The first call of a new
            # conversation hung for the full timeout in the 2026-11-10 demo test
            # and cost the agent a reload and a redraw (Q1: 211 s).
            logger.warning("%s sandbox: first call of a new session timed out; "
                           "retrying once in another new session", sandbox)
            retry_id = _get_or_create_session_id(thread_id, sandbox)
            try:
                response = _client.invoke_code_interpreter(
                    codeInterpreterIdentifier=CODE_INTERPRETER_ID,
                    sessionId=retry_id,
                    name=operation,
                    arguments=arguments,
                )
                response = _read_stream(response)
                _answered_sessions.add(retry_id)
                return response, retry_id
            except ReadTimeoutError:
                _invalidate_session_id(thread_id, sandbox)
        raise RuntimeError(
            f"The {sandbox} sandbox did not answer within {SANDBOX_READ_TIMEOUT_S} s, so "
            f"its session was reset and files loaded into it are gone. Load the data "
            f"again (load_tool_result_into_sandbox) before the next {sandbox} call."
        ) from exc
    except Exception as exc:
        message = str(exc).lower()
        is_session_issue = (
            "session" in message
            and ("not found" in message or "expired" in message or "invalid" in message or "not active" in message)
        )
        if not is_session_issue:
            raise

        _invalidate_session_id(thread_id, sandbox)
        session_id = _get_or_create_session_id(thread_id, sandbox)
        response = _client.invoke_code_interpreter(
            codeInterpreterIdentifier=CODE_INTERPRETER_ID,
            sessionId=session_id,
            name=operation,
            arguments=arguments,
        )
        return _read_stream(response), session_id


# Sandbox code is written by the LLM, and it commonly prints an image as base64
# to stdout. That text becomes the tool result, so an unextracted blob costs tens
# of thousands of tokens of context and the image never reaches the caller.
# Any run of base64 characters this long is a payload, not prose.
_B64_RUN_RE = re.compile(r"[A-Za-z0-9+/]{100,}={0,2}")

# Magic bytes → mime type, for deciding whether a decoded blob is an image.
_IMAGE_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)

_ARTIFACT_PLACEHOLDER = "[image captured as visual_artifact]"


def _sniff_image_mime(data: bytes) -> str | None:
    """Return the mime type of an image blob, or None when it is not an image."""
    for signature, mime in _IMAGE_SIGNATURES:
        if data.startswith(signature):
            return mime
    # WEBP is RIFF-framed: "RIFF" <4-byte size> "WEBP".
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _extract_base64_images(
    stdout_text: str, artifacts: list, title: str = ""
) -> tuple[str, list]:
    """Move base64 images out of stdout and into the artifact list.

    ``title`` names the figures this call extracts. Sandbox code returns plots
    by printing them, so this is where most captions have to be applied — an
    Image built here with a placeholder name keeps that placeholder all the way
    to the reader.

    Scans anywhere in the text rather than whole lines only, so a labelled print
    ("Figure 1:", a data URI prefix, several blobs on one line) is handled the
    same as a bare one. Runs even when the sandbox already returned artifacts of
    its own, since code can both save a figure and print it.

    Returns the cleaned stdout and the artifact list, which is extended in place.
    Non-image blobs are left untouched — this only claims what it can identify.
    """
    if not stdout_text.strip():
        return stdout_text, artifacts

    seen: dict[str, str] = {}          # base64 blob -> placeholder already used
    replacements: list[tuple[str, str]] = []
    named: list = []                   # images created here, to caption below

    for match in _B64_RUN_RE.finditer(stdout_text):
        blob = match.group(0)
        if blob in seen:
            continue
        try:
            data = base64.b64decode(blob, validate=True)
        except (binascii.Error, ValueError):
            continue
        mime = _sniff_image_mime(data)
        if mime is None:
            continue

        index = len(artifacts) + 1
        extracted = Image(
            id=f"visual_artifact_{index}",
            title=f"Visual Artifact {index}",
            mime_type=mime,
            data_base64=blob,
        )
        artifacts.append(extracted)
        named.append(extracted)
        seen[blob] = _ARTIFACT_PLACEHOLDER
        replacements.append((blob, _ARTIFACT_PLACEHOLDER))

    # Replace after scanning: mutating the text mid-iteration invalidates spans.
    # Every occurrence goes, so a blob echoed in both content[] and
    # structuredContent.stdout costs one artifact and no stdout bulk.
    for blob, placeholder in replacements:
        stdout_text = stdout_text.replace(blob, placeholder)

    # Numbered only when this call produced more than one figure.
    caption = (title or "").strip()
    if caption:
        for position, image in enumerate(named, start=1):
            image.title = f"{caption} ({position})" if len(named) > 1 else caption

    return stdout_text, artifacts


@tool(response_format="content_and_artifact")
def push_artifact_to_sandbox(
    artifact_ref_id: str,
    artifact_path: str,
    sandbox: Literal["analysis", "visualization"],
    thread_id: str = "shared-session-id",
) -> tuple[str, dict]:
    """
    Push a JSON artifact into a sandbox session so later engine calls can read it.
    The artifact_path must be a relative sandbox path (not an absolute path).

    This is the ONLY way data reaches the sandbox. A `metadata_path` returned by
    a characterization or modeling tool is a path inside *that service's*
    container; the sandbox cannot see it, and opening it there fails with
    FileNotFoundError. Push the artifact and read the path this tool reports.
    """
    # ArtifactManager exposes get_artifact / get_content; there has never been a
    # resolve_artifact, so this call used to raise AttributeError for every push.
    # A near-miss key (a metadata_path, a basename, a tool name) still names one
    # artifact; resolve it rather than failing the push over its shape.
    resolved = artifact_manager.resolve_ref(thread_id, artifact_ref_id)
    artifact = artifact_manager.get_artifact(thread_id, resolved) if resolved else None
    if artifact is None and resolved:
        artifact = artifact_manager.get_content(thread_id, resolved)
    if artifact is None:
        known = artifact_manager.list_refs(thread_id)
        listing = ", ".join(f"{r['artifact_ref_id']} ({r['tool_name']})" for r in known) or "none"
        summary = (
            f"Artifact ref '{artifact_ref_id}' was not found for thread '{thread_id}'. "
            f"artifact_ref_id is the id a stored tool result reports (artifact_xxxxxxxx), "
            f"not a filename or a metadata_path. Stored for this thread: {listing}"
        )
        return summary, {
            "structured_content": {
                "result": {
                    "status": "error",
                    "sandbox": sandbox,
                    "artifact_ref_id": artifact_ref_id,
                    "artifact_path": artifact_path,
                    "errors": ["artifact_not_found"],
                }
            }
        }

    # Most tool artifacts are wrapped as {"structured_content": ...}. Write only
    # the payload so downstream sandbox code can access fields directly.
    artifact_payload = artifact.get("structured_content") if isinstance(artifact, dict) else None
    artifact_to_write = artifact_payload if artifact_payload is not None else artifact

    # Captured tool content arrives as the tool's JSON string; write the object
    # so sandbox code can index it instead of parsing a quoted blob.
    if isinstance(artifact_to_write, str):
        try:
            artifact_to_write = json.loads(artifact_to_write)
        except ValueError:
            pass

    normalized_path = Path(artifact_path).as_posix().lstrip("/")
    if not normalized_path:
        normalized_path = "artifact.json"
    if not normalized_path.endswith(".json"):
        normalized_path = f"{normalized_path}.json"

    session_name = _session_name(thread_id, sandbox)
    response, session_id = _invoke_in_persistent_session(
        thread_id=thread_id,
        sandbox=sandbox,
        operation="writeFiles",
        arguments={
            "content": [
                {
                    "path": normalized_path,
                    "text": json.dumps(artifact_to_write, indent=2),
                }
            ]
        },
    )

    output_chunks = []
    errors = []
    for event in response["stream"]:
        if "result" in event:
            result = event["result"]
            for item in result.get("content", []):
                if item.get("type") == "text":
                    output_chunks.append(item.get("text", ""))
            if result.get("isError"):
                errors.append("isError=True")
        else:
            ((name, body),) = event.items()
            message = body.get("message", "")
            errors.append(f"{name}: {message}")
            output_chunks.append(f"[{name}] {message}")

    status = "ok" if not errors else "error"
    resolution_note = (
        "" if resolved == artifact_ref_id else f" (resolved '{artifact_ref_id}' to {resolved})"
    )
    summary = (
        f"Artifact written to {sandbox} sandbox at '{normalized_path}'{resolution_note}"
        if status == "ok"
        else f"Failed to write artifact to {sandbox} sandbox at '{normalized_path}'"
    )
    artifact_payload = {
        "structured_content": {
            "result": {
                "status": status,
                "sandbox": sandbox,
                "session_name": session_name,
                "session_id": session_id,
                "artifact_ref_id": artifact_ref_id,
                "artifact_path": normalized_path,
                "details": "".join(output_chunks),
                "errors": errors,
            }
        }
    }
    return summary, artifact_payload


# Pre-installed Python libraries available in the AgentCore Code Interpreter sandbox. 
# https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/code-interpreter-preinstalled-libraries.html
AVAILABLE_LIBRARIES: dict[str, dict[str, str]] = {
    "Data Analysis and Visualization": {
        "pandas": "Data manipulation and analysis",
        "polars": "Fast DataFrame library for data manipulation",
        "numpy": "Numerical computing",
        "matplotlib": "Plotting and visualization",
        "seaborn": "Statistical data visualization",
        "matplotlib-inline": "Matplotlib backend for Jupyter",
        "matplotlib-venn": "Venn diagram plotting",
        "plotly": "Interactive visualizations",
        "bokeh": "Interactive visualization library",
        "scipy": "Scientific computing",
        "statsmodels": "Statistical modeling",
        "sympy": "Symbolic mathematics",
        "numba": "Just-in-time compilation for numerical functions",
        "pyarrow": "Columnar data processing",
        "numexpr": "Fast numerical expression evaluator",
        "mizani": "Scales for Python graphics",
        "contourpy": "Contour line generation",
        "cycler": "Composable style cycles",
        "fonttools": "Font manipulation library",
        "kiwisolver": "Constraint solver",
        "pyparsing": "Parsing library",
        "python-dateutil": "Date/time utilities",
        "pytz": "Timezone definitions",
        "tzdata": "Timezone data",
        "patsy": "Statistical model specification",
        "threadpoolctl": "Thread pool control",
        "joblib": "Parallel computing utilities",
        "mpmath": "Arbitrary-precision arithmetic",
        "llvmlite": "LLVM binding for Numba",
    },
    "Machine Learning and AI": {
        "scikit-learn": "Machine learning algorithms",
        "scikit-image": "Image processing",
        "torch": "PyTorch deep learning framework",
        "torchvision": "Computer vision for PyTorch",
        "torchaudio": "Audio processing for PyTorch",
        "xgboost": "Gradient boosting framework",
        "openai": "OpenAI API client",
        "spacy": "Natural language processing",
        "spacy-legacy": "Legacy components for spaCy",
        "spacy-loggers": "Logging utilities for spaCy",
        "nltk": "Natural language toolkit",
        "textblob": "Text processing",
        "catalogue": "Tiny library for function registries",
        "confection": "Configuration system",
        "cymem": "Memory management for Cython",
        "murmurhash": "Cython bindings for MurmurHash",
        "preshed": "Cython hash tables",
        "srsly": "Serialization utilities",
        "thinc": "Machine learning library",
        "wasabi": "Lightweight console printing",
        "weasel": "Command-line interface for spaCy projects",
        "blis": "BLAS-like linear algebra library",
        "langcodes": "Language code utilities",
        "language_data": "Language data for langcodes",
        "marisa-trie": "Trie data structure",
        "absl-py": "Abseil Python common libraries",
        "mcp": "Model Context Protocol",
    },
    "Mathematical and Optimization": {
        "cvxpy": "Convex optimization",
        "ortools": "Operations research tools",
        "pulp": "Linear programming",
        "galois": "Galois field arithmetic",
        "z3-solver": "Theorem prover",
        "python_constraint2": "Constraint satisfaction problems",
        "gapstatistics": "Gap statistic for clustering",
        "oeis": "Online Encyclopedia of Integer Sequences",
        "networkx": "Network analysis",
        "igraph": "Graph analysis and visualization",
    },
    "Web and API Development": {
        "requests": "HTTP library",
        "beautifulsoup4": "Web scraping",
        "fastapi": "Modern web framework",
        "Flask": "Lightweight web framework",
        "Flask-Cors": "Cross-origin resource sharing for Flask",
        "Flask-Login": "User session management for Flask",
        "Django": "Full-featured web framework",
        "httpx": "Async HTTP client",
        "httpcore": "HTTP core library",
        "starlette": "ASGI framework",
        "uvicorn": "ASGI server",
        "gunicorn": "WSGI HTTP server",
        "Hypercorn": "ASGI server",
        "asgiref": "ASGI reference implementation",
        "Werkzeug": "WSGI utility library",
        "Jinja2": "Template engine",
        "MarkupSafe": "Safe string handling",
        "itsdangerous": "Cryptographic signing",
        "blinker": "Signal/event dispatching",
        "click-plugins": "Click plugin system",
        "tornado": "Web framework and async networking",
        "sqlparse": "SQL parser",
        "greenlet": "Lightweight coroutines",
        "aiosignal": "Async signal dispatching",
        "anyio": "Async compatibility layer",
        "certifi": "Certificate bundle",
        "dnspython": "DNS toolkit",
        "email_validator": "Email validation",
        "frozenlist": "Immutable list implementation",
        "h11": "HTTP/1.1 protocol implementation",
        "h2": "HTTP/2 protocol implementation",
        "hpack": "HTTP/2 header compression",
        "httptools": "Fast HTTP parsing",
        "hyperframe": "HTTP/2 framing layer",
        "idna": "Internationalized domain names",
        "multidict": "Multi-value dictionary",
        "priority": "HTTP/2 priority tree",
        "python-dotenv": "Environment variable management",
        "python-multipart": "Multipart form data parser",
        "shellingham": "Shell detection library",
        "sniffio": "Async library detection",
        "sse-starlette": "Server-sent events for Starlette",
        "urllib3": "HTTP client library",
        "uvloop": "Fast event loop for asyncio",
        "watchfiles": "File watching library",
        "wsproto": "WebSocket protocol implementation",
        "yarl": "URL parsing library",
    },
    "Cloud and Database": {
        "boto3": "AWS SDK for Python (boto3)",
        "duckdb": "In-process SQL database",
        "SQLAlchemy": "SQL toolkit and ORM",
        "pymongo": "MongoDB driver",
        "redis": "Redis client",
        "psycopg2-binary": "PostgreSQL adapter",
    },
    "File Processing and Documents": {
        "openpyxl": "Excel file processing",
        "xlrd": "Excel file reading",
        "XlsxWriter": "Excel file writing",
        "pyxlsb": "Excel binary format reader",
        "et-xmlfile": "XML file handling for openpyxl",
        "PyPDF2": "PDF processing",
        "pdfplumber": "PDF text extraction",
        "pdf2image": "PDF to image conversion",
        "pdfkit": "HTML to PDF conversion (requires wkhtmltopdf, not pre-installed)",
        "pypdfium2": "PDF processing library",
        "pdfminer.six": "PDF text extraction",
        "pdfrw": "PDF reader/writer",
        "python-docx": "Word document processing",
        "docx2txt": "Word document text extraction",
        "reportlab": "PDF generation",
        "fpdf": "Simple PDF generation",
        "rarfile": "RAR archive processing",
        "xml-python": "XML processing",
        "svglib": "SVG to PDF/bitmap conversion",
        "svgwrite": "SVG creation library",
        "proglog": "Progress logging",
        "lazy_loader": "Lazy module loading",
    },
    "Image and Media Processing": {
        "pillow": "Image processing",
        "opencv-python": "Computer vision",
        "imageio": "Image I/O",
        "imageio-ffmpeg": "FFmpeg plugin for imageio",
        "moviepy": "Video editing",
        "ffmpeg-python": "FFmpeg wrapper",
        "ffmpy": "FFmpeg wrapper",
        "pydub": "Audio manipulation",
        "gtts": "Google Text-to-Speech",
        "mutagen": "Audio metadata handling",
        "Wand": "ImageMagick binding",
        "imgkit": "HTML to image conversion",
        "pypng": "PNG image processing",
        "PyWavelets": "Wavelet transforms",
        "tifffile": "TIFF file processing",
    },
    "Development Tools and Utilities": {
        "pydantic": "Data validation using type hints",
        "pydantic-settings": "Settings management for Pydantic",
        "pydantic_core": "Core validation logic for Pydantic",
        "jsonschema": "JSON schema validation",
        "PyYAML": "YAML processing",
        "orjson": "Fast JSON library",
        "ujson": "Ultra fast JSON encoder/decoder",
        "click": "Command line interface creation",
        "typer": "Modern CLI framework",
        "tqdm": "Progress bars",
        "loguru": "Logging library",
        "rich": "Rich text and beautiful formatting",
        "ipython": "Interactive Python shell",
        "Faker": "Fake data generation",
        "qrcode": "QR code generation",
        "retrying": "Retry decorator",
        "tenacity": "Retry library",
        "backoff": "Backoff and retry",
        "more_itertools": "Additional iterator tools",
        "cryptography": "Cryptographic recipes and primitives",
        "bcrypt": "Password hashing",
        "PyNaCl": "Networking and Cryptography library",
        "pyOpenSSL": "OpenSSL wrapper",
        "cffi": "C Foreign Function Interface",
        "pycparser": "C parser in Python",
        "annotated-types": "Reusable constraint types",
        "typing_extensions": "Backported typing features",
        "typing_inspection": "Runtime inspection of typing",
        "astor": "AST to source code converter",
        "asttokens": "Annotate AST with source tokens",
        "executing": "Get currently executing AST node",
        "pure-eval": "Safe evaluation of expressions",
        "stack-data": "Extract data from stack frames",
        "decorator": "Decorator utilities",
        "entrypoints": "Discover entry points",
        "jedi": "Code completion library",
        "parso": "Python parser",
        "prompt_toolkit": "Interactive command line toolkit",
        "traitlets": "Configuration system",
        "wcwidth": "Terminal width calculation",
        "Pygments": "Syntax highlighting",
        "mdurl": "URL utilities for Markdown",
        "texttable": "Text table formatting",
        "xyzservices": "Source of XYZ tile services",
        "attrs": "Classes without boilerplate",
        "cachetools": "Extensible memoizing collections",
        "cloudpathlib": "Cloud storage path library",
        "cloudpickle": "Pickle for cloud computing",
        "distro": "Linux distribution information",
        "filelock": "Platform independent file locking",
        "fsspec": "Filesystem specification",
        "future": "Python 2/3 compatibility",
        "httpx-sse": "Server-sent events for HTTPX",
        "importlib_metadata": "Library metadata access",
        "importlib_resources": "Resource access for packages",
        "jsonschema-specifications": "JSON Schema specifications",
        "packaging": "Core utilities for Python packages",
        "pexpect": "Expect-like subprocess control",
        "platformdirs": "Platform-specific directories",
        "ptyprocess": "Pseudoterminal utilities",
        "referencing": "JSON reference resolution",
        "rpds-py": "Persistent data structures",
        "six": "Python 2/3 compatibility utilities",
        "smart-open": "Utils for streaming large files",
        "zipp": "Backport of pathlib-compatible object wrapper",
    },
    "Text and Markup Processing": {
        "markdown-it-py": "Markdown parser",
        "markdown2": "Markdown processor",
        "markdownify": "HTML to Markdown converter",
        "lxml": "XML and HTML processing",
        "cssselect2": "CSS selector implementation",
        "tinycss2": "CSS parser",
        "webencodings": "Character encoding for web",
        "soupsieve": "CSS selector library",
        "regex": "Alternative regular expression module",
        "chardet": "Character encoding detection",
        "charset-normalizer": "Character encoding detection",
    },
    "Geospatial and Mapping": {
        "shapely": "Geometric objects manipulation",
        "pyshp": "Shapefile library",
        "branca": "HTML/JS template library for maps",
    },
    "Document Processing Support": {
        "python-pptx": "Create and update PowerPoint (.pptx) files",
        "defusedxml": "XML bomb protection for Python stdlib modules",
        "markitdown": "Convert various file formats to Markdown",
        "xlwt": "Write data and formatting information to Excel files",
        "odfpy": "API for OpenDocument Format documents",
        "docx-mailmerge": "Mail merge for Word documents",
        "docxcompose": "Compose Word documents by concatenating/appending",
        "html5lib": "Standards-compliant library for parsing and serializing HTML",
        "xmltodict": "Convert XML to Python dictionaries",
        "tabula-py": "Extract tables from PDF files",
        "pypandoc": "Python wrapper for Pandoc document converter",
        "pypdf": "Pure Python PDF library for splitting, merging, cropping",
    },
}


@tool(response_format="content_and_artifact")
def list_available_libraries(thread_id: str = "shared-session-id") -> tuple[str, dict]:
    """
    Return the list of Python libraries that are pre-installed and available in
    the analysis_engine and visualization_engine sandboxes.

    ALWAYS call this tool BEFORE writing code for analysis_engine or
    visualization_engine so you only import libraries that actually exist in the
    sandbox. This prevents ModuleNotFoundError / ImportError from using packages
    that are not installed. The tool takes no meaningful input and simply returns
    a categorized catalog of available packages with short descriptions.
    """
    lines: list[str] = ["Pre-installed Python libraries available in the sandbox:"]
    for category, packages in AVAILABLE_LIBRARIES.items():
        lines.append(f"\n{category}:")
        for name, description in packages.items():
            lines.append(f"  - {name}: {description}")
    summary = "\n".join(lines)

    artifact = {
        "structured_content": {
            "result": {
                "status": "ok",
                "libraries": AVAILABLE_LIBRARIES,
            }
        }
    }
    return summary, artifact


@tool(response_format="content_and_artifact")
def analysis_engine(python_code: str, thread_id: str = "shared-session-id") -> tuple[str, dict]:
    """
    Execute mathematical, statistical, or data analytical Python code inside a 
    secure compute sandbox. File paths referenced in the code should be relative
    to the sandbox's root directory.

    IMPORTANT: Before writing any code for this tool, first call the
    `list_available_libraries` tool to confirm which Python packages are
    pre-installed in the sandbox. Only import libraries from that list so your
    code does not fail with ModuleNotFoundError / ImportError.
    """
    session_name = _session_name(thread_id, "analysis")
    response, session_id = _invoke_in_persistent_session(
        thread_id=thread_id,
        sandbox="analysis",
        operation="executeCode",
        arguments={
            'code': python_code,
            'language': 'python',
        }
    )
    output_chunks = []
    stderr_chunks = []
    errors = []
    for event in response["stream"]:
        if "result" in event:
            result = event["result"]
            for item in result.get("content", []):
                if item.get("type") == "text":
                    output_chunks.append(item["text"])
            sc = result.get("structuredContent") or {}
            if sc.get("stdout"):
                output_chunks.append(sc["stdout"])
            if sc.get("stderr"):
                stderr_chunks.append(sc["stderr"])
                output_chunks.append("[stderr] " + sc["stderr"])
            if result.get("isError"):
                errors.append("isError=True")
        else:
            ((name, body),) = event.items()
            message = body.get("message", "")
            errors.append(f"{name}: {message}")
            output_chunks.append(f"[{name}] {message}")

    stdout_text = "".join(output_chunks) or "Execution completed with no stdout"
    artifact = {
        "structured_content": {
            "result": {
                "stdout": stdout_text,
                "stderr": "".join(stderr_chunks),
                "session_name": session_name,
                "session_id": session_id,
                "errors": errors,
            }
        }
    }
    return stdout_text, artifact


@tool(response_format="content_and_artifact")
def load_tool_result_into_sandbox(
    tool_name: str,
    sandbox: Literal["analysis", "visualization"],
    file_name: str = "",
    thread_id: str = "shared-session-id",
) -> tuple[str, dict]:
    """
    Write the most recent result of a characterization or modeling tool into a
    sandbox as JSON, so analysis or plotting code can read the real arrays.

    Say which tool produced the data — `export_sip_spectrum`,
    `fit_pelton_cole_cole_model`, `extract_sip_features` — and this finds that
    tool's latest result for you. There is no id to quote and no path to guess:
    the reply gives the sandbox path to open.

    Prefer this over `push_artifact_to_sandbox`, which needs the exact
    artifact_ref_id. Never invent an id, and never open a `metadata_path` from a
    tool result: those paths live in another container and do not exist here.
    """
    ref = artifact_manager.resolve_ref(thread_id, tool_name)
    if ref is None:
        known = sorted({r["tool_name"] for r in artifact_manager.list_refs(thread_id)})
        return (
            f"No stored result found for a tool matching '{tool_name}'. "
            f"Results are stored for: {', '.join(known) or 'nothing yet'}. "
            "Run the tool first, then load its result.",
            {"structured_content": {"result": {"status": "error",
                                               "errors": ["no_result_for_tool"],
                                               "available_tools": known}}},
        )

    path = file_name or f"{tool_name.rsplit('__', 1)[-1]}.json"
    return push_artifact_to_sandbox.func(
        artifact_ref_id=ref, artifact_path=path, sandbox=sandbox, thread_id=thread_id
    )


# Appended to every plotting call. The tool used to return an image only when the
# code printed the figure as base64 itself; code that drew a figure and stopped
# (plt.show(), or the figure as the last expression) lost it while the call
# reported success, and the answer arrived without the plot it described
# (2026-11-09, two of three plot requests on the SMI column). Figures still open
# when the code ends are saved here and printed with a marker, so they can be
# told apart from images the code printed itself.
_AUTO_FIGURE_MARK = "__AUTO_FIGURE__:"
_AUTO_FIGURE_EPILOGUE = f"""

try:
    import io as _af_io, base64 as _af_b64, sys as _af_sys
    if "matplotlib.pyplot" in _af_sys.modules:
        import matplotlib.pyplot as _af_plt
        for _af_n in _af_plt.get_fignums():
            _af_buf = _af_io.BytesIO()
            _af_plt.figure(_af_n).savefig(_af_buf, format="png", dpi=150, bbox_inches="tight")
            print("{_AUTO_FIGURE_MARK}" + _af_b64.b64encode(_af_buf.getvalue()).decode())
        _af_plt.close("all")
except Exception as _af_e:
    print("auto figure capture failed:", repr(_af_e))
"""

NO_FIGURE_ERROR = (
    "Error: no figure was produced, so none will be shown. visualization_engine only "
    "draws figures: to inspect or compute data use analysis_engine. To plot, draw the "
    "data with matplotlib (do not close the figure) and call again. Never draw a "
    "placeholder or text-only figure to satisfy this tool, and do not describe a "
    "figure that was not made."
)


def _split_auto_figures(stdout_text: str) -> tuple[str, list[str]]:
    """Separate the epilogue's figures from the rest of stdout."""
    kept, auto = [], []
    for line in stdout_text.splitlines():
        if line.startswith(_AUTO_FIGURE_MARK):
            auto.append(line[len(_AUTO_FIGURE_MARK):].strip())
        else:
            kept.append(line)
    return "\n".join(kept), auto


@tool(response_format="content_and_artifact")
def visualization_engine(
    plotting_code: str,
    figure_title: str,
    thread_id: str = "shared-session-id",
) -> tuple[str, dict]:
    """
    generate visual plots, cross sections, or HTML interfaces by running rendering code inside the sandbox.
    The rendering code should output a base64 encoded string of the generated visualization, which will be decoded and returned by this tool.
    File paths referenced in the code should be relative to the sandbox's root directory.

    ALWAYS pass `figure_title`: a short caption naming what the figure shows and
    which data it is drawn from, e.g. "Phase spectra with fitted Pelton model,
    col11_10mMNaCl 2024-01-04 vs 2024-01-22". It is displayed under the figure
    in the interface, so a reader who sees only the picture still knows what it
    is. Without it the figure is captioned with a meaningless placeholder.

    IMPORTANT: Before writing any code for this tool, first call the
    `list_available_libraries` tool to confirm which Python packages are
    pre-installed in the sandbox. Only import libraries from that list so your
    code does not fail with ModuleNotFoundError / ImportError.
    """

    # A blank caption is the same defect as no caption: the reader gets a
    # placeholder. Fail the call so it is re-made with one.
    if not (figure_title or "").strip():
        return (
            "figure_title is required: pass a short caption naming what the figure "
            "shows and which run or series it is drawn from, then call again.",
            {"structured_content": {"result": {"status": "error",
                                               "errors": ["figure_title_missing"]}}},
        )

    session_name = _session_name(thread_id, "visualization")
    response, session_id = _invoke_in_persistent_session(
        thread_id=thread_id,
        sandbox="visualization",
        operation="executeCode",
        arguments={
            'code': plotting_code + _AUTO_FIGURE_EPILOGUE,
            'language': 'python',
        }
    )

    stdout_chunks = []
    stderr_chunks = []
    artifacts = []
    errors = []

    for event in response["stream"]:
        if "result" in event:
            result = event["result"]
            for item in result.get("content", []):
                t = item.get("type")
                if t == "text":
                    stdout_chunks.append(item.get("text", ""))
                elif t == "image":
                    data = item.get("data") or b""
                    artifacts.append({
                        "name": item.get("name") or "image",
                        "mimeType": item.get("mimeType", "image/png"),
                        "data": base64.b64encode(data).decode("utf-8"),
                    })
                elif t == "resource":
                    res = item.get("resource", {}) or {}
                    blob = res.get("blob")
                    if blob is not None:
                        artifacts.append({
                            "name": item.get("name") or "file",
                            "mimeType": res.get("mimeType", "application/octet-stream"),
                            "data": base64.b64encode(blob).decode("utf-8"),
                        })
                    elif res.get("text") is not None:
                        artifacts.append({
                            "name": item.get("name") or "file",
                            "mimeType": res.get("mimeType", "text/plain"),
                            "text": res["text"],
                        })

            sc = result.get("structuredContent") or {}
            if sc.get("stdout"): stdout_chunks.append(sc["stdout"])
            if sc.get("stderr"): stderr_chunks.append(sc["stderr"])
            if result.get("isError"):
                errors.append("isError=True")
        else:
            # exception variants: validationException, accessDeniedException, etc.
            ((name, body),) = event.items()
            errors.append(f"{name}: {body.get('message', '')}")

    stdout_text = "\n".join(stdout_chunks)

    # Keep printed images out of the tool result: stdout becomes the LLM's tool
    # message, so an inline base64 blob is pure context cost.
    # The caption travels with the artifact: by the time the frontend renders
    # the image, the code that drew it is long gone.
    # structuredContent.stdout repeats content[] text, so each figure line can
    # appear twice; keep each once.
    stdout_text, auto_figures = _split_auto_figures(stdout_text)
    auto_figures = list(dict.fromkeys(auto_figures))
    stdout_text, artifacts = _extract_base64_images(stdout_text, artifacts, figure_title)
    if not artifacts and auto_figures:
        # Only when the code returned no image of its own, so a figure it both
        # printed and left open is not shown twice.
        _, artifacts = _extract_base64_images("\n".join(auto_figures), artifacts, figure_title)
    if not artifacts and not errors:
        errors.append("no_figure_produced")
        # First, so the agent and the tool-call log both read it as a failure.
        stdout_text = NO_FIGURE_ERROR + ("\n\n" + stdout_text if stdout_text.strip() else "")

    title = (figure_title or "").strip()
    if title:
        multiple = len(artifacts) > 1
        for index, item in enumerate(artifacts, start=1):
            if isinstance(item, dict) and not item.get("title"):
                item["title"] = f"{title} ({index})" if multiple else title

    structured_result = {
        "stdout": stdout_text,
        "stderr": "".join(stderr_chunks),
        "session_name": session_name,
        "session_id": session_id,
        "visual_artifacts": artifacts,
        "errors": errors,
    }

    summary = stdout_text or "Visualization execution completed"
    artifact = {
        "structured_content": {
            "result": structured_result
        }
    }
    return summary, artifact
