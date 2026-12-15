"""
CDK App entrypoint — SIP MVP Agent Infrastructure (account 096429910977).

Architecture:
    SipSharedInfraStack  — VPC, ECS Cluster, internal ALB, Service Connect namespace, SGs, S3 logs
    SipEtlPipelineStack  — S3 landing + processed buckets, ingest Lambda, DLQ
    SipAgentBackendStack — Task Def + Bedrock/AgentCore/S3 IAM + Langfuse secrets
    SipCharToolStack     — Characterization MCP service + S3 read access
    SipModelToolStack    — Modeling MCP service
    SipRagToolStack      — RAG MCP service + AOSS + Bedrock embed access
    SipFrontendStack     — Streamlit frontend

Deploy commands:
    cdk deploy sip-shared-infra-dev --exclusively --require-approval never --profile "$PROFILE"
    cdk deploy sip-agent-dev        --exclusively --require-approval never --profile "$PROFILE"
    cdk deploy --all                --require-approval never --profile "$PROFILE"

Only ENV=dev is wired up today: config.py defines prod for the shared infra
only, so ENV=prod fails fast in get_agent_config() until prod service configs
are added.

PROFILE=geophysics-admin
"""

import os
from aws_cdk import App, Environment, aws_iam as iam

from config import (
    get_etl_config,
    get_shared_infra_config,
    get_agent_config,
    get_char_config,
    get_modeling_config,
    get_rag_config,
    get_frontend_config,
)
from stacks import (
    SharedInfraStack,
    SipEtlPipelineStack,
    EcsServiceStack,
    SipAgentBackendStack,
    SipCharToolStack,
    SipRagToolsStack,
)

app = App()

env_name = os.getenv("ENV", "dev")

infra_config    = get_shared_infra_config(env_name)
etl_config      = get_etl_config(env_name)
agent_config    = get_agent_config(env_name)
char_config     = get_char_config(env_name)
modeling_config = get_modeling_config(env_name)
rag_config      = get_rag_config(env_name)
frontend_config = get_frontend_config(env_name)

cdk_env = Environment(
    account=os.getenv("CDK_DEFAULT_ACCOUNT", "096429910977"),
    region=os.getenv("CDK_DEFAULT_REGION", infra_config.AWS_DEFAULT_REGION),
)

# ====================
# SHARED INFRA — ALB, ECS Cluster, Service Connect namespace, SGs, S3 logs
# ====================
shared_infra = SharedInfraStack(
    app,
    infra_config.STACK_NAME,
    config=infra_config,
    env=cdk_env,
    description=f"SIP shared infrastructure ({infra_config.ENV_NAME}) — ALB, ECS Cluster, SGs",
)

# ====================
# ETL PIPELINE — S3 landing bucket, ingest Lambda, S3 processed bucket
# ====================
# Independent of the ECS cluster: nothing here attaches to the ALB or the
# Service Connect namespace, so it has no dependency on shared infra.
etl_pipeline = SipEtlPipelineStack(
    app,
    etl_config.STACK_NAME,
    config=etl_config,
    env=cdk_env,
    description=f"SIP ingest pipeline ({etl_config.ENV_NAME}) — upload, clean, store",
)

# ====================
# AGENT BACKEND — FastAPI/LangGraph + Bedrock + AgentCore + S3 + Langfuse
# ====================
agent = SipAgentBackendStack(
    app,
    agent_config.STACK_NAME,
    config=agent_config,
    shared_infra=shared_infra,
    env=cdk_env,
    description=f"SIP agent backend ({agent_config.ENV_NAME}) — {', '.join(agent_config.PATH_PATTERN)}",
)
agent.add_dependency(shared_infra)

# ====================
# CHARACTERIZATION TOOL — FastMCP streamable-http + S3 read (rawdata)
# ====================
char_tool = SipCharToolStack(
    app,
    char_config.STACK_NAME,
    config=char_config,
    shared_infra=shared_infra,
    env=cdk_env,
    description=f"SIP characterization MCP tool ({char_config.ENV_NAME}) — {', '.join(char_config.PATH_PATTERN)}",
)
char_tool.add_dependency(shared_infra)

# ====================
# MODELING TOOL — FastMCP streamable-http + PHREEQC/OpenPNM
# ====================
model_tool = EcsServiceStack(
    app,
    modeling_config.STACK_NAME,
    config=modeling_config,
    shared_infra=shared_infra,
    env=cdk_env,
    description=f"SIP modeling MCP tool ({modeling_config.ENV_NAME}) — {', '.join(modeling_config.PATH_PATTERN)}",
)
model_tool.add_dependency(shared_infra)

# ====================
# RAG TOOL — FastMCP + AOSS (OpenSearch Serverless) + Bedrock embed
# ====================
rag_tool = SipRagToolsStack(
    app,
    rag_config.STACK_NAME,
    config=rag_config,
    shared_infra=shared_infra,
    env=cdk_env,
    description=f"SIP RAG MCP tool ({rag_config.ENV_NAME}) — {', '.join(rag_config.PATH_PATTERN)}",
)
rag_tool.add_dependency(shared_infra)

# ====================
# FRONTEND — Streamlit, calls agent via Service Connect
# ====================
frontend = EcsServiceStack(
    app,
    frontend_config.STACK_NAME,
    config=frontend_config,
    shared_infra=shared_infra,
    env=cdk_env,
    description=f"SIP frontend ({frontend_config.ENV_NAME}) — {', '.join(frontend_config.PATH_PATTERN)}",
)
frontend.add_dependency(shared_infra)

# The upload panel writes directly into the landing bucket, so the frontend
# task role needs PutObject there — and nothing more. It must not be able to
# write clean data: only the ingest Lambda may do that.
frontend.service.task_definition.task_role.add_to_principal_policy(
    iam.PolicyStatement(
        effect=iam.Effect.ALLOW,
        actions=["s3:PutObject"],
        resources=[
            f"arn:aws:s3:::{etl_config.LANDING_BUCKET_NAME}/{etl_config.UPLOAD_PREFIX}*"
        ],
    )
)
# It also reads manifests back, to show an upload resolving to a dataset.
frontend.service.task_definition.task_role.add_to_principal_policy(
    iam.PolicyStatement(
        effect=iam.Effect.ALLOW,
        actions=["s3:GetObject", "s3:ListBucket"],
        resources=[
            f"arn:aws:s3:::{etl_config.PROCESSED_BUCKET_NAME}",
            f"arn:aws:s3:::{etl_config.PROCESSED_BUCKET_NAME}/*",
        ],
    )
)
frontend.add_dependency(etl_pipeline)
char_tool.add_dependency(etl_pipeline)

# ====================
# SERVICE CONNECT ORDERING
# ====================
# ECS injects a task's Service Connect client configuration when the task
# STARTS, and that configuration lists the service *names* registered in the
# namespace at that moment. Endpoints (task IPs) update dynamically afterwards,
# but names do not: a task started before a service was registered can never
# resolve it, and reports itself healthy while doing so.
#
# On a cold deploy of the whole namespace the agent would otherwise come up
# first (CDK has no reason to order it) and every MCP lookup would fail with
# "Name or service not known" until someone forced a new deployment. These
# dependencies make the tools deploy first and the frontend last.
#
# The reference app (dvzaicsm/Chao_TEST/infra-cdk) does NOT do this; it avoids
# the problem only because its agent has been redeployed since its tools were
# created.
agent.add_dependency(char_tool)
agent.add_dependency(model_tool)
agent.add_dependency(rag_tool)
frontend.add_dependency(agent)

app.synth()
