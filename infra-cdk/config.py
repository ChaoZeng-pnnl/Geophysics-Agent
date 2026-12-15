from typing import List, Optional
from pydantic_settings import BaseSettings


class SharedInfraConfig(BaseSettings):
    """Shared infrastructure (ALB, ECS Cluster, VPC, S3 logs). One instance per environment."""

    ENV_NAME: str = "DEV"
    STACK_NAME: str = "sip-shared-infra"

    VPC_ID: str = "vpc-0c9fbc806f6406ae4"

    # Private-tier subnets, one per AZ (us-west-2a / us-west-2b). Tasks take no
    # public IP: this VPC has no NAT gateway, and egress runs through
    # tgw-00b150f23dd84996d, the shared PNNL transit gateway.
    #
    # These MUST be the Private-tier subnets. SubnetFilter.by_ids() below is
    # applied to CDK's default subnet selection, which is PRIVATE_WITH_EGRESS —
    # so naming Public subnet IDs here filters down to an empty set and the ALB
    # is synthesised with "Subnets": [], which CloudFormation rejects with
    # "At least two subnets in two different Availability Zones must be
    # specified". That is what broke the first deploy of this stack.
    #
    # This mirrors dvzaicsm/Chao_TEST/infra-cdk (account 678292441952), whose
    # five services run this way against the same transit gateway.
    SUBNET_IDS: List[str] = [
        "subnet-07ce354bd04ec59cd",
        "subnet-0889800129015d693",
    ]

    CLUSTER_NAME: str = "sip-cluster"
    # HTTPS listener port. Plain HTTP:80 is hardcoded alongside it.
    ALB_PORT: int = 443

    # HTTPS termination on the ALB.
    #
    # ACM certificate for geophysics.pnnl.gov, ISSUED 2026-09-02, expires
    # 2027-03-18:
    #   arn:aws:acm:us-west-2:096429910977:certificate/
    #     a2d9fcb0-0dbc-4436-9069-48316c8b432a
    #
    # Keep the validation CNAME published in PNNL DNS permanently — ACM reuses
    # it for automatic renewal, and renewal fails silently if it is removed.
    #
    # REDIRECT_HTTP_TO_HTTPS makes the HTTP:80 default action a 301 to
    # HTTPS://#{host}:443/#{path}?#{query} — every plain-HTTP request is sent to
    # the HTTPS listener with host, path and query preserved.
    #
    # Set True deliberately, ahead of DNS. Until geophysics.pnnl.gov resolves to
    # this ALB, anyone using the raw internal-sip-sh-...elb.amazonaws.com
    # address is redirected to an HTTPS URL on that same hostname, where the ALB
    # presents the geophysics.pnnl.gov certificate — a name mismatch that
    # verifying clients (browsers, curl without -k) will refuse. That is the
    # accepted trade: the redirect is correct and in place, and the raw-hostname
    # entry point is unavailable until the DNS record exists.
    DOMAIN_NAME: Optional[str] = "geophysics.pnnl.gov"
    CERTIFICATE_ID: Optional[str] = "a2d9fcb0-0dbc-4436-9069-48316c8b432a"
    REDIRECT_HTTP_TO_HTTPS: bool = True

    SERVICE_CONNECT_NAMESPACE: str = "sip_sc"

    # Who may reach the internal ALB. This mirrors the reference deployment
    # (dvzaicsm/Chao_TEST/infra-cdk), whose geode.pnnl.gov ALB uses the same
    # three sources.
    #
    # The prefix list is the important one: pl-07fb11e7fcb865e8c is PNNL's
    # org-shared "PNNL Internal Clients" list (shared from 732267348128) and
    # currently resolves to 10.20.0.0/16 (Azure VPN), 10.100.0.0/16 (on-prem
    # managed network) and 130.20.0.0/16 (campus). Because AWS maintains it,
    # client ranges stay correct without editing this file.
    #
    # The three CIDRs below were placeholders in the original config and cover
    # none of the real client networks — with only those, every browser request
    # was dropped by the security group before reaching a listener.
    ALB_ALLOWED_CIDRS: List[str] = [
        "10.15.103.0/24",
        "10.15.244.0/24",
        "10.115.0.0/22",
    ]
    ALB_ALLOWED_IPS: List[str] = [
        "172.18.65.0/24",
        "172.18.68.0/24",
    ]
    ALB_ALLOWED_PREFIX_LIST_IDS: List[str] = [
        "pl-07fb11e7fcb865e8c",  # PNNL Internal Clients
    ]

    AWS_DEFAULT_REGION: str = "us-west-2"

    class Config:
        env_prefix = ""


class DevSharedInfraConfig(SharedInfraConfig):
    ENV_NAME: str = "DEV"
    STACK_NAME: str = "sip-shared-infra-dev"
    CLUSTER_NAME: str = "sip-cluster-dev"


class ProdSharedInfraConfig(SharedInfraConfig):
    ENV_NAME: str = "PROD"
    STACK_NAME: str = "sip-shared-infra-prod"
    CLUSTER_NAME: str = "sip-cluster-prod"


class ServiceConfig(BaseSettings):
    """Configuration for a single ECS service attached to the shared ALB."""

    SERVICE_NAME: str = "my-service"
    STACK_NAME: str = "my-service-stack"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: Optional[str] = None

    ECR_REPO_NAME: str = "my-service"

    CONTAINER_PORT: int = 8000
    CONTAINER_CPU: int = 1024
    CONTAINER_MEMORY: int = 2048


    SERVICE_CONNECT_DNS_NAME: Optional[str] = None
    CONTAINER_ENV: dict[str, str] = {}

    # Explicit IAM task-role name. Needed when something outside CloudFormation
    # has to reference the role by ARN before the stack exists — the RAG tool's
    # OpenSearch Serverless data access policy is the case in point. Leave None
    # to let CDK generate a name.
    TASK_ROLE_NAME: Optional[str] = None

    PATH_PATTERN: List[str] = ["/*"]
    ROUTING_PRIORITY: int = 100

    HEALTH_CHECK_PATH: str = "/health"
    HEALTH_CHECK_INTERVAL: int = 30

    MIN_TASKS: int = 1
    MAX_TASKS: int = 4
    REQUESTS_PER_TARGET: int = 100
    SCALE_IN_COOLDOWN: int = 300
    SCALE_OUT_COOLDOWN: int = 30

    STICKINESS_COOKIE_NAME: Optional[str] = None

    class Config:
        env_prefix = ""


# ---------------------------------------------------------------------------
# SIP ETL Pipeline (S3 landing -> Lambda -> S3 processed)
# ---------------------------------------------------------------------------

class EtlPipelineConfig(BaseSettings):
    """Ingest pipeline: two existing buckets and the function between them.

    Both buckets already exist and are not managed by this stack — it imports
    them, adds the notification, and grants access. The landing bucket is
    read-only to the pipeline: uploads are immutable.
    """

    ENV_NAME: str = "DEV"
    STACK_NAME: str = "sip-etl-pipeline-dev"

    LANDING_BUCKET_NAME: str = "geophysics-landing-zone"
    PROCESSED_BUCKET_NAME: str = "geophysics-processed-zone"
    # Key prefix the frontend writes under. The event filter is scoped to it,
    # so nothing else dropped in the bucket triggers an ingest.
    UPLOAD_PREFIX: str = "uploads/"

    # Athena/Glue database over the processed data. Tables use partition
    # projection, so nothing has to crawl the bucket.
    GLUE_DATABASE: str = "geophysics_sip"

    ECR_REPO_NAME: str = "sip-etl-lambda"
    IMAGE_TAG: str = "latest"
    FUNCTION_NAME: str = "sip-etl-ingest-dev"
    # Sized for CPU, not for data: an invocation uses ~230 MB, but Lambda
    # scales vCPU with memory and importing pandas/pyarrow/numpy is heavy. At
    # 1024 MB (~0.6 vCPU) the init phase exceeded Lambda's 10 s ceiling, so the
    # runtime re-ran init inside the invoke and a 1.3 s job billed 16 s.
    MEMORY_MB: int = 2048
    TIMEOUT_SECONDS: int = 300
    RETRY_ATTEMPTS: int = 2
    LOG_LEVEL: str = "INFO"

    AWS_DEFAULT_REGION: str = "us-west-2"

    class Config:
        env_prefix = ""


class DevEtlPipelineConfig(EtlPipelineConfig):
    ENV_NAME: str = "DEV"
    STACK_NAME: str = "sip-etl-pipeline-dev"


# ---------------------------------------------------------------------------
# SIP Agent Backend
# ---------------------------------------------------------------------------

class SipAgentBackendConfig(ServiceConfig):
    """Agent orchestrator — FastAPI/LangGraph, Bedrock + AgentCore + S3."""

    # Service Connect URLs are used by tools_client.py inside the container.
    # Each MCP tool listens on its own port (8100/8101/8102) so a single host or
    # compose file can run all of them, and so ALB/Service Connect port names
    # stay unambiguous.
    #
    # MCP_PATH below mirrors each tool's ALB path prefix, because the ALB does
    # not strip prefixes: /sip-char/mcp arrives at the container as /sip-char/mcp.
    CONTAINER_ENV: dict[str, str] = {
        # LangGraph counts every model call and every tool call as a step, so a
        # single scientific question — list runs, QC two runs, fit both, export,
        # load into the sandbox, plot, search the literature — spends 40-50 on
        # its own. At the library default of 50 those turns died with
        # GraphRecursionError ("Sorry, need more steps"), losing all the work
        # already done. 150 leaves room for a multi-run analysis while still
        # stopping a genuine loop.
        "AGENT_RECURSION_LIMIT": "150",
        # Pin the model here. Nothing used to, so the task fell back to the
        # default inside utilities/models.py — and when Bedrock retired that
        # model version, every /agent/query answered
        # "ResourceNotFoundException: This model version has reached the end of
        # its life" while /agent/health still reported ok. models.py now refuses
        # to start without this variable, so a retired id can only ever be a
        # visible value here, never a silent default.
        #
        # us.anthropic.claude-sonnet-5-5 is the US cross-region inference
        # profile; the 5.x ids carry no date or -v1:0 suffix. Confirm the exact
        # string is enabled for this account before deploying:
        #   aws bedrock list-inference-profiles --region us-west-2
        "LLM_MODEL_NAME": "us.anthropic.claude-sonnet-5-5",
        # Output cap per model call. The code default was 4096, and a full
        # column analysis -- three electrode pairs, timeline, budgets, fit,
        # limitations -- ran past it: the live answer stopped mid-sentence in its
        # confounder table. The same budget also has to hold any tool call whose
        # arguments are large arrays.
        "MODEL_MAX_TOKENS": "16000",
        # Deliberately empty: Claude 5.x rejects temperature with HTTP 400.
        # See the MODEL_TEMPERATURE comment in utilities/models.py.
        "MODEL_TEMPERATURE": "",
        "CHARACTERIZATION_MCP_URL": "http://sip-char-tool:8100/sip-char/",
        "MODELING_MCP_URL":         "http://sip-model-tool:8101/sip-model/",
        "RAG_MCP_URL":              "http://sip-rag-tool:8102/sip-rag/",
        "CHARACTERIZATION_HEALTH_URL": "http://sip-char-tool:8100/health",
        "MODELING_HEALTH_URL":         "http://sip-model-tool:8101/health",
        "RAG_HEALTH_URL":              "http://sip-rag-tool:8102/health",
    }

    # Langfuse observability credentials. The secret holds LANGFUSE_SECRET_KEY,
    # LANGFUSE_PUBLIC_KEY, LANGFUSE_BASE_URL and LANGFUSE_HOST; each is injected
    # as an ECS task secret, never as plaintext in the task definition.
    #
    # LANGFUSE_HOST duplicates LANGFUSE_BASE_URL on purpose. requirements.txt
    # allows langfuse>=3.0,<5.0, and that range straddles a rename: 3.x reads
    # only LANGFUSE_HOST, 4.x prefers LANGFUSE_BASE_URL and keeps HOST as a
    # deprecated fallback. With only one of them set, a 3.x install would fall
    # back to https://cloud.langfuse.com and ship traces off-site.
    #
    # Must be the *complete* ARN including the six-character suffix --
    # Secret.from_secret_complete_arn rejects a bare name.
    # Leave empty to skip Langfuse injection.
    LANGFUSE_SECRET_ARN: str = (
        "arn:aws:secretsmanager:us-west-2:096429910977:secret:sip-langfuse-iMkyyy"
    )


class DevSipAgentBackendConfig(SipAgentBackendConfig):
    SERVICE_NAME: str = "sip-agent"
    STACK_NAME: str = "sip-agent-dev"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: str = "sip-agent-dev"
    ECR_REPO_NAME: str = "sip-agent-backend"
    CONTAINER_PORT: int = 8200
    CONTAINER_CPU: int = 2048
    CONTAINER_MEMORY: int = 4096
    SERVICE_CONNECT_DNS_NAME: str = "sip-agent"
    PATH_PATTERN: List[str] = ["/agent", "/agent/*"]
    ROUTING_PRIORITY: int = 20
    HEALTH_CHECK_PATH: str = "/agent/health"
    STICKINESS_COOKIE_NAME: str = "SIPLB"
    MIN_TASKS: int = 1
    MAX_TASKS: int = 2


# ---------------------------------------------------------------------------
# SIP Characterization Tool (FastMCP, streamable-http)
# ---------------------------------------------------------------------------
# NOTE: The Dockerfile CMD must launch with streamable-http transport and bind
# 0.0.0.0 — FastMCP defaults to stdio on 127.0.0.1:
#   CMD ["python", "mcp_server.py", "--transport", "streamable-http",
#        "--host", "0.0.0.0", "--port", "8100"]

class DevSipCharacterizationConfig(ServiceConfig):
    SERVICE_NAME: str = "sip-char-tool"
    STACK_NAME: str = "sip-char-tool-dev"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: str = "sip-char-tool-dev"
    ECR_REPO_NAME: str = "sip-characterization-tool"
    CONTAINER_PORT: int = 8100
    CONTAINER_CPU: int = 2048
    CONTAINER_MEMORY: int = 4096
    SERVICE_CONNECT_DNS_NAME: str = "sip-char-tool"
    PATH_PATTERN: List[str] = ["/sip-char", "/sip-char/*"]
    ROUTING_PRIORITY: int = 30
    HEALTH_CHECK_PATH: str = "/health"
    STICKINESS_COOKIE_NAME: str = "SIPLB"
    MIN_TASKS: int = 1
    CONTAINER_ENV: dict[str, str] = {
        # Clean datasets written by the ETL pipeline. The tool no longer parses
        # instrument exports, so it never reads the raw prefix.
        "SIP_PROCESSED_URI": "s3://geophysics-processed-zone",
        # The ALB does not strip path prefixes, so serve MCP at the prefix it
        # routes — same convention as dvz-rag-tools (/rag/) in the reference app.
        "MCP_PATH": "/sip-char/",
    }


# ---------------------------------------------------------------------------
# SIP Modeling Tool (FastMCP, streamable-http)
# ---------------------------------------------------------------------------
# NOTE: Same Dockerfile CMD requirement as Characterization (port 8101).

class DevSipModelingConfig(ServiceConfig):
    SERVICE_NAME: str = "sip-model-tool"
    STACK_NAME: str = "sip-model-tool-dev"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: str = "sip-model-tool-dev"
    ECR_REPO_NAME: str = "sip-modeling-tool"
    CONTAINER_PORT: int = 8101
    CONTAINER_CPU: int = 2048
    CONTAINER_MEMORY: int = 4096
    SERVICE_CONNECT_DNS_NAME: str = "sip-model-tool"
    PATH_PATTERN: List[str] = ["/sip-model", "/sip-model/*"]
    ROUTING_PRIORITY: int = 40
    HEALTH_CHECK_PATH: str = "/health"
    STICKINESS_COOKIE_NAME: str = "SIPLB"
    MIN_TASKS: int = 1
    CONTAINER_ENV: dict[str, str] = {
        "MODELING_OUTPUT_DIR": "/tmp/modeling_outputs",
        "MCP_PATH": "/sip-model/",
        # Wall-clock budget for one PHREEQC tool call. Pinned here rather than
        # left to the code default so the deployed limit is visible in the task
        # definition. Kept under the client's own timeout on purpose: a call
        # that overruns should come back as a PHREEQC timeout naming the stage
        # it died at, not as a dropped connection the agent cannot explain.
        "PHREEQC_TIMEOUT_S": "60",
    }


# ---------------------------------------------------------------------------
# SIP RAG Tool (FastMCP + AOSS)
# ---------------------------------------------------------------------------

class SipRagToolConfig(ServiceConfig):
    """RAG tool — AOSS + Bedrock embed access."""

    AOSS_ENDPOINT: str = "https://bkho4fn6jixgejmnz8p7.aoss.us-west-2.on.aws"
    AOSS_INDEX: str = "geophysics-corpus"
    # OpenSearch ML *connector* model id, not a Bedrock model id — utilities.py
    # passes this straight into the `neural` query clause, which only accepts an
    # OpenSearch model id. A Bedrock id here makes neural/hybrid search fail.
    AOSS_MODEL_ID: str = "7130892a-f040-4169-8539-3aaeeec64e1b"
    AWS_REGION: str = "us-west-2"
    AOSS_COLLECTION_ARN: Optional[str] = "arn:aws:aoss:us-west-2:096429910977:collection/bkho4fn6jixgejmnz8p7"


class DevSipRagToolConfig(SipRagToolConfig):
    SERVICE_NAME: str = "sip-rag-tool"
    STACK_NAME: str = "sip-rag-tool-dev"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: str = "sip-rag-tool-dev"
    ECR_REPO_NAME: str = "sip-rag-tool"
    CONTAINER_PORT: int = 8102
    CONTAINER_CPU: int = 1024
    CONTAINER_MEMORY: int = 2048
    SERVICE_CONNECT_DNS_NAME: str = "sip-rag-tool"
    # Must match the principal added to the AOSS data access policy
    # "geophysics-corpus-access". IAM aoss:APIAccessAll alone is NOT sufficient:
    # AOSS also requires the principal to appear in the collection's data access
    # policy, otherwise every query returns 403.
    TASK_ROLE_NAME: str = "sip-rag-tool-task-role-dev"
    PATH_PATTERN: List[str] = ["/sip-rag", "/sip-rag/*"]
    ROUTING_PRIORITY: int = 10
    HEALTH_CHECK_PATH: str = "/health"
    STICKINESS_COOKIE_NAME: str = "SIPLB"
    MIN_TASKS: int = 1
    CONTAINER_ENV: dict[str, str] = {
        "MCP_PATH": "/sip-rag/",
    }


# ---------------------------------------------------------------------------
# SIP Frontend (Streamlit)
# ---------------------------------------------------------------------------

class DevSipFrontendConfig(ServiceConfig):
    SERVICE_NAME: str = "sip-frontend"
    STACK_NAME: str = "sip-frontend-dev"
    ENV_NAME: str = "DEV"
    ECS_SERVICE_NAME: str = "sip-frontend-dev"
    ECR_REPO_NAME: str = "sip-frontend"
    CONTAINER_PORT: int = 8501
    CONTAINER_CPU: int = 1024
    CONTAINER_MEMORY: int = 2048
    SERVICE_CONNECT_DNS_NAME: str = "sip-frontend"
    PATH_PATTERN: List[str] = ["/sip-frontend", "/sip-frontend/*"]
    ROUTING_PRIORITY: int = 50
    # Streamlit serves its health endpoint underneath --server.baseUrlPath,
    # so the target-group check must include the /sip-frontend prefix.
    HEALTH_CHECK_PATH: str = "/sip-frontend/_stcore/health"
    MIN_TASKS: int = 1
    MAX_TASKS: int = 2
    CONTAINER_ENV: dict[str, str] = {
        # Agent reachable via Service Connect inside the cluster
        "SIP_API_URL": "http://sip-agent:8200",
        # A time-series turn runs many tool calls, each behind a model round
        # trip. At the client default of 300 s one observed turn was cut off at
        # 4m59s with the answer all but finished — the work is done server-side
        # and thrown away. The series-level characterization tools cut the call
        # count, and this leaves room for the ones that are still long.
        "SIP_API_TIMEOUT": "900",
        # Uploads go straight to the ETL landing bucket; the processed store is
        # read back to resolve an upload to its dataset.
        "SIP_LANDING_BUCKET": "geophysics-landing-zone",
        "SIP_PROCESSED_URI": "s3://geophysics-processed-zone",
    }


# ---------------------------------------------------------------------------
# Environment maps
# ---------------------------------------------------------------------------

_SHARED_INFRA_MAP = {
    "dev":  DevSharedInfraConfig,
    "prod": ProdSharedInfraConfig,
}

_ETL_MAP = {
    "dev": DevEtlPipelineConfig,
}

_AGENT_MAP = {
    "dev": DevSipAgentBackendConfig,
}

_CHAR_MAP = {
    "dev": DevSipCharacterizationConfig,
}

_MODELING_MAP = {
    "dev": DevSipModelingConfig,
}

_RAG_MAP = {
    "dev": DevSipRagToolConfig,
}

_FRONTEND_MAP = {
    "dev": DevSipFrontendConfig,
}


def _get(mapping: dict, env_name: str):
    env_name = env_name.lower()
    cls = mapping.get(env_name)
    if cls is None:
        raise ValueError(f"Unknown env '{env_name}'. Valid: {', '.join(mapping)}")
    return cls()


def get_shared_infra_config(env_name: str = "dev") -> SharedInfraConfig:
    return _get(_SHARED_INFRA_MAP, env_name)

def get_etl_config(env_name: str = "dev") -> EtlPipelineConfig:
    return _get(_ETL_MAP, env_name)

def get_agent_config(env_name: str = "dev") -> SipAgentBackendConfig:
    return _get(_AGENT_MAP, env_name)

def get_char_config(env_name: str = "dev") -> ServiceConfig:
    return _get(_CHAR_MAP, env_name)

def get_modeling_config(env_name: str = "dev") -> ServiceConfig:
    return _get(_MODELING_MAP, env_name)

def get_rag_config(env_name: str = "dev") -> SipRagToolConfig:
    return _get(_RAG_MAP, env_name)

def get_frontend_config(env_name: str = "dev") -> ServiceConfig:
    return _get(_FRONTEND_MAP, env_name)
