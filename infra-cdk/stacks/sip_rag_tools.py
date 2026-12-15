"""
SIP RAG Tools Stack.

Extends EcsServiceStack with:
- Amazon OpenSearch Serverless (AOSS) data access — aoss:APIAccessAll
- Amazon Bedrock embed model access (Titan Text Embed v2)
- Environment variables injected to match rag-tool/utilities.py and schema.py
"""

from aws_cdk import aws_iam as iam
from constructs import Construct

from config import SipRagToolConfig
from .shared_infra import SharedInfraStack
from .ecs_service import EcsServiceStack


class SipRagToolsStack(EcsServiceStack):
    """RAG MCP tool service with AOSS + Bedrock access."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: SipRagToolConfig,
        shared_infra: SharedInfraStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, config=config, shared_infra=shared_infra, **kwargs)

        container = self.service.task_definition.default_container

        # Env vars read by rag-tool/utilities.py and schema.py
        container.add_environment("AOSS_ENDPOINT", config.AOSS_ENDPOINT)
        container.add_environment("OPENSEARCH_INDEX", config.AOSS_INDEX)
        container.add_environment("AOSS_MODEL_ID", config.AOSS_MODEL_ID)
        container.add_environment("AWS_REGION", config.AWS_REGION)
        container.add_environment("REGION_NAME", config.AWS_REGION)

        task_role = self.service.task_definition.task_role

        aoss_resources = (
            [config.AOSS_COLLECTION_ARN]
            if config.AOSS_COLLECTION_ARN
            else [f"arn:aws:aoss:{config.AWS_REGION}:{self.account}:collection/*"]
        )
        task_role.add_to_principal_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["aoss:APIAccessAll"],
                resources=aoss_resources,
            )
        )

        task_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name("AmazonBedrockLimitedAccess")
        )
