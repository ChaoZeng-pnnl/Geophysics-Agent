#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
# vim: tabstop=2 shiftwidth=2 softtabstop=2 expandtab

import aws_cdk as cdk

from aws_cdk import (
  Stack,
  aws_ec2,
  aws_ecs
)

from constructs import Construct
from config.config import resolve_subnet_type


class ECSFargateServiceClickhouseStack(Stack):

  def __init__(self, scope: Construct, construct_id: str,
    vpc,
    ecs_cluster,
    ecs_task_definition,
    sg_efs_inbound,
    cloud_map_service,
    config,
    **kwargs) -> None:

    super().__init__(scope, construct_id, **kwargs)

    self.sg_clickhouse_client = aws_ec2.SecurityGroup(self, 'ClickhouseClientSG',
      vpc=vpc,
      allow_all_outbound=True,
      description='security group for clickhouse client',
    )
    cdk.Tags.of(self.sg_clickhouse_client).add('Name', 'clickhouse-client-sg')

    sg_clickhouse_server = aws_ec2.SecurityGroup(self, 'ECSFargateServiceSG',
      vpc=vpc,
      allow_all_outbound=True,
      description="Allow inbound from VPC for ECS Fargate Service",
    )
    sg_clickhouse_server.add_ingress_rule(peer=self.sg_clickhouse_client,
      connection=aws_ec2.Port.tcp(8123),
      description='clickhouse http interface')
    sg_clickhouse_server.add_ingress_rule(peer=self.sg_clickhouse_client,
      connection=aws_ec2.Port.tcp(9000),
      description='clickhouse http interface')
    cdk.Tags.of(sg_clickhouse_server).add('Name', 'clickhouse-server-sg')

    self.fargate_service = aws_ecs.FargateService(self, "FargateService",
      service_name="clickhouse",
      cluster=ecs_cluster,
      task_definition=ecs_task_definition,
      desired_count=1,
      # Stop the old task BEFORE starting the replacement.
      #
      # ClickHouse is a singleton over one EFS volume and takes an exclusive
      # lock on /var/lib/clickhouse. The ECS default (min 50% / max 200%) starts
      # the new task while the old one still holds that lock, so the replacement
      # dies immediately with exit code 76 (CANNOT_OPEN_FILE) and the service
      # flaps forever without ever rolling. 0/100 accepts a short gap instead --
      # correct for a single-writer store, and the only way a redeploy of this
      # service can succeed.
      min_healthy_percent=0,
      max_healthy_percent=100,
      security_groups=[sg_clickhouse_server, sg_efs_inbound],
      vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.ecs_subnet_type)),
    )
    self.fargate_service.associate_cloud_map_service(
      service=cloud_map_service,
      container_port=self.fargate_service.task_definition.default_container.container_port)
    cdk.Tags.of(self.fargate_service).add('Name', 'langfuse_clickhouse')

    self.clickhouse_migration_url = f"clickhouse://{cloud_map_service.service_name}.{cloud_map_service.namespace.namespace_name}:9000"
    self.clickhouse_url = f"http://{cloud_map_service.service_name}.{cloud_map_service.namespace.namespace_name}:8123"
    # Outputs:
    #   ClickhouseMigrationUrl = clickhouse://clickhouse.langfuse.local:9000
    #   ClickhouseUrl = http://clickhouse.langfuse.local:8123


    cdk.CfnOutput(self, "ClickhouseUrl",
      value=self.clickhouse_url,
      export_name=f'{self.stack_name}-ClickhouseUrl')
    cdk.CfnOutput(self, "ClickhouseMigrationUrl",
      value=self.clickhouse_migration_url,
      export_name=f'{self.stack_name}-ClickhouseMigrationUrl')

    # Point the service at the task definition FAMILY, not an exact revision.
    #
    # ECS task definitions are immutable: any edit replaces the resource and
    # changes its ARN. With that ARN wired across stacks, CloudFormation refuses
    # the update -- "Cannot update export ... as it is in use by ..." -- which
    # blocks every task-definition change, not just one. Referencing the family
    # keeps the revision out of the cross-stack export and lets ECS resolve the
    # latest ACTIVE revision.
    #
    # Consequence: a task-definition change alone no longer rolls the service.
    # Follow it with
    #   aws ecs update-service --cluster <cluster> --service <svc> --force-new-deployment
    self.fargate_service.node.default_child.add_property_override(
      "TaskDefinition", ecs_task_definition.family)

    # Availability Zone rebalancing is incompatible with maximumPercent <= 100
    # ("AZ Rebalancing does not support maximumPercent <= 100 % as deployment
    # configuration"), and the 0/100 config above is required to avoid the EFS
    # lock collision. This service is a single task pinned to one EFS volume, so
    # there is nothing meaningful to rebalance across AZs anyway.
    #
    # aws-cdk-lib 2.177.0 does not expose this on the L2 FargateService, so it is
    # set on the underlying CfnService.
    self.fargate_service.node.default_child.add_property_override(
      "AvailabilityZoneRebalancing", "DISABLED")

    cdk.CfnOutput(self, "FargateServiceName",
      value=self.fargate_service.service_name,
      export_name=f'{self.stack_name}-FargateServiceName')
    cdk.CfnOutput(self, "FargateServiceArn",
      value=self.fargate_service.service_arn,
      export_name=f'{self.stack_name}-FargateServiceArn')
    cdk.CfnOutput(self, "TaskDefinitionFamily",
      value=ecs_task_definition.family,
      export_name=f'{self.stack_name}-TaskDefinitionFamily')
    cdk.CfnOutput(self, "ClusterName",
      value=self.fargate_service.cluster.cluster_name,
      export_name=f'{self.stack_name}-ClusterName')
