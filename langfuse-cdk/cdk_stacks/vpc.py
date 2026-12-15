#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
# vim: tabstop=2 shiftwidth=2 softtabstop=2 expandtab

import aws_cdk as cdk

from aws_cdk import (
  Stack,
  aws_ec2,
)
from constructs import Construct
from config.config import resolve_subnet_type


class VpcStack(Stack):

  def __init__(self, scope: Construct, construct_id: str, config, **kwargs) -> None:
    super().__init__(scope, construct_id, **kwargs)

    if config.use_existing_vpc and config.existing_vpc_id:
      self.vpc = aws_ec2.Vpc.from_lookup(self, 'ExistingVPC',
        vpc_id=config.existing_vpc_id
      )
    else:
      #XXX: To use more than 2 AZs, be sure to specify the account and region on your stack.
      #XXX: https://docs.aws.amazon.com/cdk/api/latest/python/aws_cdk.aws_ec2/Vpc.html
      self.vpc = aws_ec2.Vpc(self, 'VPC',
        ip_addresses=aws_ec2.IpAddresses.cidr(config.vpc_cidr),
        max_azs=config.vpc_max_azs,

        # 'subnetConfiguration' specifies the "subnet groups" to create.
        # Every subnet group will have a subnet for each AZ, so this
        # configuration will create `2 groups × N AZs = 2N` subnets.
        subnet_configuration=[
          {
            "cidrMask": config.subnet_cidr_mask,
            "name": "Public",
            "subnetType": aws_ec2.SubnetType.PUBLIC,
          },
          {
            "cidrMask": config.subnet_cidr_mask,
            "name": "Private",
            "subnetType": resolve_subnet_type(config.subnet_type)
          }
        ],
        gateway_endpoints={
          "S3": aws_ec2.GatewayVpcEndpointOptions(
            service=aws_ec2.GatewayVpcEndpointAwsService.S3
          )
        }
      )

    cdk.CfnOutput(self, 'VPCID', value=self.vpc.vpc_id,
      export_name=f'{self.stack_name}-VPCID')
