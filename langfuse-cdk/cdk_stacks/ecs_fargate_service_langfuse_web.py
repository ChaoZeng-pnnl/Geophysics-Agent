#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
# vim: tabstop=2 shiftwidth=2 softtabstop=2 expandtab

import aws_cdk as cdk

from aws_cdk import (
  Stack,
  aws_ec2,
  aws_ecs,
  aws_elasticloadbalancingv2 as elbv2
)

from constructs import Construct
from config.config import resolve_subnet_type


class ECSFargateServiceLangfuseWebStack(Stack):

  def __init__(self, scope: Construct, construct_id: str,
    vpc,
    ecs_cluster,
    ecs_task_definition,
    sg_redis_client,
    sg_rds_client,
    sg_clickhouse_client,
    sg_alb,
    alb_listener,
    config,
    **kwargs) -> None:

    super().__init__(scope, construct_id, **kwargs)

    sg_fargate_service = aws_ec2.SecurityGroup(self, 'ECSFargateServiceSG',
      vpc=vpc,
      allow_all_outbound=True,
      description="Allow inbound from ALB only for Langfuse Web ECS tasks",
    )
    # Only allow traffic from the ALB security group — NOT from 0.0.0.0/0
    sg_fargate_service.add_ingress_rule(
      peer=sg_alb,
      connection=aws_ec2.Port.tcp(3000),
      description='langfuse-web from ALB only'
    )
    cdk.Tags.of(sg_fargate_service).add('Name', 'langfuse-web-sg')

    self.fargate_service = aws_ecs.FargateService(self, "FargateService",
      service_name="langfuse_web",
      cluster=ecs_cluster,
      task_definition=ecs_task_definition,
      desired_count=config.langfuse_web_desired_count,
      min_healthy_percent=50,
      security_groups=[sg_fargate_service, sg_redis_client, sg_rds_client, sg_clickhouse_client],
      vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.ecs_subnet_type)),
    )
    cdk.Tags.of(self.fargate_service).add('Name', 'langfuse_web')

    alb_target_group = alb_listener.add_targets("ECS",
      port=3000,
      protocol=elbv2.ApplicationProtocol.HTTP,
      health_check=elbv2.HealthCheck(
        path="/api/public/health",
        port="3000",
        protocol=elbv2.Protocol.HTTP,
        healthy_http_codes="200",
        interval=cdk.Duration.seconds(30),
        timeout=cdk.Duration.seconds(10),
        healthy_threshold_count=2,
        unhealthy_threshold_count=3,
      )
    )
    alb_target_group.add_target(self.fargate_service)

    # Setup autoscaling policy
    scalable_target = self.fargate_service.auto_scale_task_count(max_capacity=config.langfuse_web_max_capacity)
    scalable_target.scale_on_cpu_utilization(
      id="Autoscaling",
      target_utilization_percent=config.langfuse_web_autoscale_cpu_target,
      scale_in_cooldown=cdk.Duration.seconds(60),
      scale_out_cooldown=cdk.Duration.seconds(60),
    )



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
    cdk.CfnOutput(self, "LoadBalancerDNS",
      value=f'http://{alb_listener.load_balancer.load_balancer_dns_name}',
      export_name=f'{self.stack_name}-LoadBalancerDNS')
