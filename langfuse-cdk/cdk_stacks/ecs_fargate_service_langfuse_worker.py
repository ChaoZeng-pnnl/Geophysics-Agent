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


class ECSFargateServiceLangfuseWorkerStack(Stack):

  def __init__(self, scope: Construct, construct_id: str,
    vpc,
    ecs_cluster,
    ecs_task_definition,
    sg_redis_client,
    sg_rds_client,
    sg_clickhouse_client,
    config,
    **kwargs) -> None:

    super().__init__(scope, construct_id, **kwargs)

    sg_fargate_service = aws_ec2.SecurityGroup(self, 'ECSFargateServiceSG',
      vpc=vpc,
      allow_all_outbound=True,
      description="Security group for Langfuse Worker ECS tasks (no public ingress)",
    )
    # Worker is internal-only — only allow ingress from within the VPC
    sg_fargate_service.add_ingress_rule(
      peer=aws_ec2.Peer.ipv4(vpc.vpc_cidr_block),
      connection=aws_ec2.Port.tcp(3030),
      description='langfuse-worker from VPC only'
    )
    cdk.Tags.of(sg_fargate_service).add('Name', 'langfuse-worker-sg')

    self.fargate_service = aws_ecs.FargateService(self, "FargateService",
      service_name="langfuse_worker",
      cluster=ecs_cluster,
      task_definition=ecs_task_definition,
      desired_count=config.langfuse_worker_desired_count,
      min_healthy_percent=50,
      security_groups=[sg_fargate_service, sg_redis_client, sg_rds_client, sg_clickhouse_client],
      vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.ecs_subnet_type)),
    )
    cdk.Tags.of(self.fargate_service).add('Name', 'langfuse_worker')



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
