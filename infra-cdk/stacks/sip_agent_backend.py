"""
SIP Agent Backend Stack.

Extends EcsServiceStack with:
- Amazon Bedrock access (LLM invocations)
- BedrockAgentCoreFullAccess (code interpreter sandbox)
- Scoped S3 read access for the SIP rawdata bucket
- Optional Langfuse observability credentials from Secrets Manager
"""

from aws_cdk import (
    aws_iam as iam,
    aws_ecs as ecs,
    aws_secretsmanager as secretsmanager,
)
from constructs import Construct

from config import SipAgentBackendConfig, get_etl_config
from .shared_infra import SharedInfraStack
from .ecs_service import EcsServiceStack

# S3 bucket holding raw SIP CSV files (read-only access for the agent).
# Same source of truth as the characterization tool's grant.
SIP_PROCESSED_BUCKET = get_etl_config().PROCESSED_BUCKET_NAME


class SipAgentBackendStack(EcsServiceStack):
    """ECS service stack for the SIP agent orchestrator."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: SipAgentBackendConfig,
        shared_infra: SharedInfraStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, config=config, shared_infra=shared_infra, **kwargs)

        task_definition = self.service.task_definition

        task_definition.task_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name("AmazonBedrockLimitedAccess")
        )

        bedrock_agentcore_policy = iam.ManagedPolicy.from_aws_managed_policy_name(
            "BedrockAgentCoreFullAccess"
        )
        task_definition.task_role.add_managed_policy(bedrock_agentcore_policy)
        task_definition.execution_role.add_managed_policy(bedrock_agentcore_policy)

        # Scoped S3 read for rawdata — task role only (execution role does not need data access).
        task_definition.task_role.add_to_principal_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    f"arn:aws:s3:::{SIP_PROCESSED_BUCKET}",
                    f"arn:aws:s3:::{SIP_PROCESSED_BUCKET}/*",
                ],
            )
        )

        langfuse_secret_arn = getattr(config, "LANGFUSE_SECRET_ARN", "")
        if langfuse_secret_arn:
            container = task_definition.default_container
            langfuse_secret = secretsmanager.Secret.from_secret_complete_arn(
                self, "LangfuseSecret", langfuse_secret_arn
            )
            for field in (
                "LANGFUSE_SECRET_KEY",
                "LANGFUSE_PUBLIC_KEY",
                "LANGFUSE_BASE_URL",
                "LANGFUSE_HOST",
            ):
                container.add_secret(
                    field, ecs.Secret.from_secrets_manager(langfuse_secret, field)
                )
            langfuse_secret.grant_read(task_definition.execution_role)
            langfuse_secret.grant_read(task_definition.task_role)
