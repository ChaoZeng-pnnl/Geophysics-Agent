"""
Centralized configuration for Langfuse CDK deployment.

This config file follows the same pydantic-based pattern as app_cdk/config/config.py.
To deploy to different AWS accounts/environments, create a new config class 
(e.g., MyOrgProdConfig) with your own values.

Usage in app.py:
    from config.config import get_config
    cfg = get_config()  # reads LANGFUSE_ENV env var, defaults to "dev"
"""

import os
from typing import List, Dict, Optional
from pydantic_settings import BaseSettings
from pydantic import Field
from aws_cdk import aws_ec2

_SUBNET_TYPE_MAP = {
    "PRIVATE_WITH_EGRESS": aws_ec2.SubnetType.PRIVATE_WITH_EGRESS,
    "PRIVATE_ISOLATED": aws_ec2.SubnetType.PRIVATE_ISOLATED,
    "PUBLIC": aws_ec2.SubnetType.PUBLIC,
}


def resolve_subnet_type(subnet_type_str: str) -> aws_ec2.SubnetType:
    """Convert a config string like 'PRIVATE_ISOLATED' to the CDK SubnetType enum."""
    result = _SUBNET_TYPE_MAP.get(subnet_type_str.upper())
    if result is None:
        raise ValueError(
            f"Invalid subnet_type '{subnet_type_str}'. "
            f"Valid options: {list(_SUBNET_TYPE_MAP.keys())}"
        )
    return result


class LangfuseBaseConfig(BaseSettings):
    """Base configuration with sensible defaults for all Langfuse deployments."""

    # ---------- Deployment identity ----------
    env_name: str = "dev"
    stack_prefix: str = "Langfuse"  # Prefix for all CloudFormation stack names

    # ---------- AWS account / region ----------
    aws_account: str = "096429910977"
    aws_region: str = "us-west-2"    # If empty, uses CDK_DEFAULT_REGION env var

    # ---------- VPC ----------
    use_existing_vpc: bool = True
    existing_vpc_id: str = "vpc-0c9fbc806f6406ae4"           # Only used when use_existing_vpc=True
    vpc_cidr: str = "10.15.228.0/24"     # Only used when creating new VPC
    vpc_max_azs: int = 3
    subnet_cidr_mask: int = 20

    # Subnet type for data-layer resources (RDS, Redis, EFS).
    # Options: "PRIVATE_WITH_EGRESS", "PRIVATE_ISOLATED", "PUBLIC"
    subnet_type: str = "PRIVATE_ISOLATED"

    # Subnet type for compute resources (ECS Fargate tasks).
    # PRIVATE_WITH_EGRESS is required for Fargate to pull images from ECR
    # and reach AWS services when VPC Interface Endpoints are not available.
    ecs_subnet_type: str = "PRIVATE_WITH_EGRESS"

    # ---------- Aurora PostgreSQL ----------
    db_cluster_name: str = "langfuse-db"
    db_serverless: bool = True          # True = Aurora Serverless v2, False = provisioned
    db_instance_class: str = "r6g"      # Only used when db_serverless=False
    db_instance_size: str = "large"     # Only used when db_serverless=False
    db_serverless_min_acu: float = 0.5  # Min ACUs for Serverless v2 (0.5 = smallest)
    db_serverless_max_acu: float = 4.0  # Max ACUs for Serverless v2
    db_engine_version: str = "18.3"     # Aurora PostgreSQL version. NOTE: _AURORA_PG_VERSION_MAP
                                        # in cdk_stacks/aurora_postgresql.py only maps up to 17.2;
                                        # anything outside it falls through to the default,
                                        # AuroraPostgresEngineVersion.of("18.3", "18"). 18.3 is what
                                        # actually gets deployed (and what the reference account runs).
    db_backup_retention_days: int = 3
    db_backup_window: str = "03:00-04:00"
    db_password_length: int = 8

    # ---------- ElastiCache / Redis ----------
    redis_node_type: str = "cache.t3.small"
    redis_engine: str = "valkey"
    redis_engine_version: str = "7.2"
    redis_num_cache_clusters: int = 1
    redis_automatic_failover: bool = False
    redis_parameter_group_name: str = "default.valkey7"
    redis_snapshot_retention_days: int = 3
    redis_snapshot_window: str = "19:00-21:00"
    redis_maintenance_window: str = "mon:21:00-mon:22:30"
    redis_replication_group_id: str = "langfuse-cache"

    # ---------- ECS Cluster ----------
    ecs_cluster_name: str = "langfuse"

    # ---------- ECR Repositories ----------
    # Pin exact versions, never a floating major tag. The Docker Hub tag "3"
    # moved from 3.224.4 to 3.225.6 between the reference account's mirror
    # (2026-07-30) and this account's (2026-09-01). 3.224.4 tops out at ClickHouse
    # migration 0037; 3.225.6 adds 0038 and 0039_create_events_full. 0038 applied
    # cleanly, but 0039 needs ClickHouse 25.x
    # syntax -- "INDEX ... TYPE text(tokenizer = splitByNonAlpha)" and
    # "SETTINGS enable_full_text_index = 1" -- which 24.12.3.47 below does not
    # have. It failed, left schema_migrations dirty at version 39, and from then
    # on langfuse-web aborted at startup with "Dirty database version 39" before
    # binding a port, so the ECS service never stabilised and
    # LangfuseDevWebECSServiceStack rolled back.
    #
    # 3.224.4 is what the reference deployment (account 678292441952) runs
    # against this same ClickHouse image digest. Do not bump the Langfuse
    # version without bumping ClickHouse to 25.x in the same change.
    ecr_repositories: List[Dict] = [
        {
            "repository_name": "langfuse-web",
            "docker_image_name": "langfuse/langfuse",
            "tag": "3.224.4"
        },
        {
            "repository_name": "langfuse-worker",
            "docker_image_name": "langfuse/langfuse-worker",
            "tag": "3.224.4"
        },
        {
            "repository_name": "clickhouse",
            "docker_image_name": "clickhouse",
            "tag": "24.12.3.47"
        }
    ]

    # ---------- ECS Task - ClickHouse ----------
    clickhouse_cpu: int = 2048          # 1 vCPU
    clickhouse_memory_mib: int = 4096   # 4 GB

    # ---------- ECS Task - Langfuse Web ----------
    langfuse_web_cpu: int = 2048        # 2 vCPU
    langfuse_web_memory_mib: int = 4096 # 4 GB
    langfuse_web_desired_count: int = 1
    langfuse_web_max_capacity: int = 2
    langfuse_web_autoscale_cpu_target: int = 70

    # ---------- ECS Task - Langfuse Worker ----------
    langfuse_worker_cpu: int = 2048        # 2 vCPU
    langfuse_worker_memory_mib: int = 4096 # 4 GB
    langfuse_worker_desired_count: int = 1

    # ---------- Service Discovery ----------
    private_dns_namespace_name: str = "langfuse.local"

    # ---------- ALB ----------
    alb_internet_facing: bool = False  # False = internal ALB (not reachable from internet - not set in code anymore)
    alb_certificate_arn: str = ""  # If provided, HTTPS listener is created

    # ---------- Access Control / Security ----------
    # CIDRs allowed to reach the ALB (e.g. your VPN, office IP, VPC CIDR).
    # If empty list, no CIDR-based ingress rules are added to the ALB SG.
    alb_allowed_cidrs: List[str] = ["10.15.103.0/24", "10.15.244.0/24", "10.115.0.0/22"]

    # Individual IPs or CIDRs allowed to reach the ALB.
    # Bare IPs get a /32 suffix automatically; CIDR notation (e.g. /24) is kept as-is.
    alb_allowed_ips: List[str] = ["172.18.65.0/24", "172.18.68.0/24"]

    # Existing security group IDs (or prefix list IDs) that should be allowed to reach the ALB.
    # If empty list, no SG-based ingress rules are added.
    #
    # sg-06db3346f5b96d468 is sip-shared-infra-dev-EcsSecurityGroup, the SG every
    # SIP ECS task runs under. Without it the SIP agent cannot post traces: the
    # tasks sit in 10.15.228.0/26 and 10.15.228.64/26, which none of the CIDRs
    # above cover, so the ALB security group drops them before any listener sees
    # the request. The reference deployment (account 678292441952) grants the
    # equivalent dvz-shared-infra-dev-EcsSecurityGroup on its Langfuse ALB.
    alb_allowed_security_group_ids: List[str] = [
        "pl-07fb11e7fcb865e8c",
        "sg-06db3346f5b96d468",
    ]

    # subnet ids for ALB (only used if alb_internet_facing=False, i.e. internal ALB)
    alb_subnet_ids: List[str] = ["subnet-07ce354bd04ec59cd", "subnet-0889800129015d693"]

    # ---------- Langfuse Worker environment variables ----------
    langfuse_worker_env: Dict[str, str] = {
        "NODE_ENV": "production",
        "SALT": "<SET-ME: openssl rand -base64 32>",
        "ENCRYPTION_KEY": "<SET-ME: openssl rand -hex 32>",
        "TELEMETRY_ENABLED": "true",
        "LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES": "true"
    }

    # ---------- Langfuse Web environment variables ----------
    langfuse_web_env: Dict[str, str] = {
        "NODE_ENV": "production",
        "NEXTAUTH_SECRET": "<SET-ME: openssl rand -base64 32>",
        "SALT": "<SET-ME: openssl rand -base64 32>",
        "ENCRYPTION_KEY": "<SET-ME: openssl rand -hex 32>",
        "HOSTNAME": "0.0.0.0",
        "LANGFUSE_S3_MEDIA_DOWNLOAD_URL_EXPIRY_SECONDS": "604800",
        "TELEMETRY_ENABLED": "true",
        "LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES": "true",
        "LANGFUSE_SDK_CI_SYNC_PROCESSING_ENABLED": "false",
        "LANGFUSE_READ_FROM_POSTGRES_ONLY": "false",
        "LANGFUSE_READ_FROM_CLICKHOUSE_ONLY": "true",
        "LANGFUSE_RETURN_FROM_CLICKHOUSE": "true"
    }

    # ---------- S3 ----------
    s3_removal_policy_destroy: bool = True  # True for dev, False for prod


# ---------------------------------------------------------------------------
# Staged / environment-specific configs
# ---------------------------------------------------------------------------

class LangfuseDevConfig(LangfuseBaseConfig):
    """Development environment configuration."""
    env_name: str = "dev"
    stack_prefix: str = "LangfuseDev"
    db_instance_class: str = "r6g"
    db_instance_size: str = "large"
    redis_node_type: str = "cache.t3.small"
    s3_removal_policy_destroy: bool = True


class LangfuseTestConfig(LangfuseBaseConfig):
    """Test environment configuration."""
    env_name: str = "test"
    stack_prefix: str = "LangfuseTest"
    db_instance_class: str = "r6g"
    db_instance_size: str = "large"
    redis_node_type: str = "cache.t3.small"
    s3_removal_policy_destroy: bool = True


class LangfuseProdConfig(LangfuseBaseConfig):
    """Production environment configuration."""
    env_name: str = "prod"
    stack_prefix: str = "LangfuseProd"
    db_instance_class: str = "r6g"
    db_instance_size: str = "xlarge"
    db_backup_retention_days: int = 7
    redis_node_type: str = "cache.r6g.large"
    redis_num_cache_clusters: int = 2
    redis_automatic_failover: bool = True
    langfuse_web_max_capacity: int = 4
    langfuse_worker_desired_count: int = 2
    s3_removal_policy_destroy: bool = False


# ---------------------------------------------------------------------------
# Config factory
# ---------------------------------------------------------------------------

_CONFIG_MAP = {
    "dev": LangfuseDevConfig,
    "test": LangfuseTestConfig,
    "prod": LangfuseProdConfig,
}


def get_config(env_name: Optional[str] = None) -> LangfuseBaseConfig:
    """
    Return the appropriate config for the given environment.

    Resolution order:
      1. Explicit `env_name` argument
      2. LANGFUSE_ENV environment variable
      3. Falls back to "dev"
    """
    env = env_name or os.environ.get("LANGFUSE_ENV", "dev")
    config_cls = _CONFIG_MAP.get(env.lower(), LangfuseDevConfig)
    return config_cls()
