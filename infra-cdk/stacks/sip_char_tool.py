"""
SIP Characterization Tool Stack.

Extends EcsServiceStack with read access to the processed SIP data bucket.

The task needs this because SIP_PROCESSED_URI is an s3:// prefix in ECS: the
tools read each dataset's manifest and Parquet table straight out of the
bucket the ETL pipeline writes. Without this grant every list/QC/fit call
fails with an S3 AccessDenied.

Read-only on purpose. Clean datasets are written by the ingest Lambda and by
nothing else, so a bug in an analysis tool cannot corrupt stored data.
"""

from aws_cdk import aws_iam as iam
from constructs import Construct

from config import ServiceConfig, get_etl_config
from .shared_infra import SharedInfraStack
from .ecs_service import EcsServiceStack

# The bucket holding clean datasets. Taken from the ETL pipeline config rather
# than repeated here: this grant and the SIP_PROCESSED_URI the container reads
# must name the same bucket, and a copied literal is how they drift apart.
SIP_PROCESSED_BUCKET = get_etl_config().PROCESSED_BUCKET_NAME


class SipCharToolStack(EcsServiceStack):
    """ECS service stack for the SIP characterization MCP tool."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: ServiceConfig,
        shared_infra: SharedInfraStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, config=config, shared_infra=shared_infra, **kwargs)

        self.service.task_definition.task_role.add_to_principal_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    f"arn:aws:s3:::{SIP_PROCESSED_BUCKET}",
                    f"arn:aws:s3:::{SIP_PROCESSED_BUCKET}/*",
                ],
            )
        )
