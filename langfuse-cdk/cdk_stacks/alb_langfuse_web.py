#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
# vim: tabstop=2 shiftwidth=2 softtabstop=2 expandtab

import aws_cdk as cdk

from aws_cdk import (
  Duration,
  Stack,
  aws_ec2,
  aws_certificatemanager as acm,
  aws_elasticloadbalancingv2 as elbv2
)

from constructs import Construct
from config.config import resolve_subnet_type


class ALBLangfuseWebStack(Stack):

  def __init__(self, scope: Construct, construct_id: str, vpc, config, **kwargs) -> None:

    super().__init__(scope, construct_id, **kwargs)

    self.sg_alb = aws_ec2.SecurityGroup(self, 'LoadBalancerSG',
      vpc=vpc,
      allow_all_outbound=True,
      description="Allow inbound for Langfuse Web",
    )
    cdk.Tags.of(self.sg_alb).add('Name', 'langfuse-web-alb-sg')

    # --- CIDR-based ingress rules ---
    for cidr in config.alb_allowed_cidrs:
      self.sg_alb.add_ingress_rule(
        peer=aws_ec2.Peer.ipv4(cidr),
        connection=aws_ec2.Port.tcp(80),
        description=f'HTTP from {cidr}'
      )
      self.sg_alb.add_ingress_rule(
        peer=aws_ec2.Peer.ipv4(cidr),
        connection=aws_ec2.Port.tcp(443),
        description=f'HTTPS from {cidr}'
      )

    # --- Individual IP address ingress rules (auto /32) ---
    for ip in config.alb_allowed_ips:
      ip_cidr = ip if '/' in ip else f'{ip}/32'
      self.sg_alb.add_ingress_rule(
        peer=aws_ec2.Peer.ipv4(ip_cidr),
        connection=aws_ec2.Port.tcp(80),
        description=f'HTTP from {ip_cidr}'
      )
      self.sg_alb.add_ingress_rule(
        peer=aws_ec2.Peer.ipv4(ip_cidr),
        connection=aws_ec2.Port.tcp(443),
        description=f'HTTPS from {ip_cidr}'
      )

    # --- Security group / prefix list based ingress rules ---
    for entry_id in config.alb_allowed_security_group_ids:
      if entry_id.startswith('pl-'):
        # It's a managed prefix list (e.g. VPN prefix list)
        peer = aws_ec2.Peer.prefix_list(entry_id)
      else:
        # It's a security group ID
        peer = aws_ec2.SecurityGroup.from_security_group_id(
          self, f'AllowedSG-{entry_id}', entry_id
        )
      self.sg_alb.add_ingress_rule(
        peer=peer,
        connection=aws_ec2.Port.tcp(80),
        description=f'HTTP from {entry_id}'
      )
      self.sg_alb.add_ingress_rule(
        peer=peer,
        connection=aws_ec2.Port.tcp(443),
        description=f'HTTPS from {entry_id}'
      )

    self.load_balancer = elbv2.ApplicationLoadBalancer(self, "LoadBalancer",
      vpc=vpc,
      internet_facing=False,
      security_group=self.sg_alb,
      vpc_subnets=aws_ec2.SubnetSelection(subnet_filters=[aws_ec2.SubnetFilter.by_ids(config.alb_subnet_ids)]),
      idle_timeout=Duration.minutes(16)
    )
    self.load_balancer.apply_removal_policy(cdk.RemovalPolicy.DESTROY)

    # If a certificate ARN is provided, create an HTTPS listener; otherwise HTTP.
    # IMPORTANT: open=False prevents CDK from auto-adding a 0.0.0.0/0 ingress
    # rule on the listener port. Without it, CDK adds a wide-open rule that
    # bypasses the explicit SG rules defined above.
    if config.alb_certificate_arn:
      certificate = acm.Certificate.from_certificate_arn(self, "Certificate", config.alb_certificate_arn)
      self.alb_listener = self.load_balancer.add_listener("Listener",
        protocol=elbv2.ApplicationProtocol.HTTPS,
        certificates=[certificate],
        open=False)
      self.load_balancer_url = f'https://{self.load_balancer.load_balancer_dns_name}'
    else:
      self.alb_listener = self.load_balancer.add_listener("Listener",
        protocol=elbv2.ApplicationProtocol.HTTP,
        open=False)
      self.load_balancer_url = f'http://{self.load_balancer.load_balancer_dns_name}'


    cdk.CfnOutput(self, "LoadBalancerDNS",
      value=self.load_balancer_url,
      export_name=f'{self.stack_name}-LoadBalancerDNS')
