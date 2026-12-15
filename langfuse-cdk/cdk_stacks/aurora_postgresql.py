#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
# vim: tabstop=2 shiftwidth=2 softtabstop=2 expandtab

import json

import aws_cdk as cdk

from aws_cdk import (
  Stack,
  aws_ec2,
  aws_logs,
  aws_rds,
  aws_secretsmanager
)

from constructs import Construct
from config.config import resolve_subnet_type


# Map string names to CDK instance class / size enums
_INSTANCE_CLASS_MAP = {
  "t3": aws_ec2.InstanceClass.T3,
  "t4g": aws_ec2.InstanceClass.T4G,
  "r5": aws_ec2.InstanceClass.R5,
  "r6g": aws_ec2.InstanceClass.R6G,
  "r7g": aws_ec2.InstanceClass.R7G,
  "m5": aws_ec2.InstanceClass.M5,
  "m6g": aws_ec2.InstanceClass.M6G,
}

_INSTANCE_SIZE_MAP = {
  "medium": aws_ec2.InstanceSize.MEDIUM,
  "large": aws_ec2.InstanceSize.LARGE,
  "xlarge": aws_ec2.InstanceSize.XLARGE,
  "2xlarge": aws_ec2.InstanceSize.XLARGE2,
}

_AURORA_PG_VERSION_MAP = {
  "15.4": aws_rds.AuroraPostgresEngineVersion.VER_15_4,
  "15.5": aws_rds.AuroraPostgresEngineVersion.VER_15_5,
  "15.6": aws_rds.AuroraPostgresEngineVersion.VER_15_6,
  "15.7": aws_rds.AuroraPostgresEngineVersion.VER_15_7,
  "15.8": aws_rds.AuroraPostgresEngineVersion.VER_15_8,
  "15.9": aws_rds.AuroraPostgresEngineVersion.VER_15_9,
  "16.1": aws_rds.AuroraPostgresEngineVersion.VER_16_1,
  "16.2": aws_rds.AuroraPostgresEngineVersion.VER_16_2,
  "16.3": aws_rds.AuroraPostgresEngineVersion.VER_16_3,
  "16.4": aws_rds.AuroraPostgresEngineVersion.VER_16_4,
  "16.5": aws_rds.AuroraPostgresEngineVersion.VER_16_5,
  "16.6": aws_rds.AuroraPostgresEngineVersion.VER_16_6,
  "17.1": aws_rds.AuroraPostgresEngineVersion.VER_17_1,
  "17.2": aws_rds.AuroraPostgresEngineVersion.VER_17_2,
}


class AuroraPostgresqlStack(Stack):

  def __init__(self, scope: Construct, construct_id: str, vpc, config, **kwargs) -> None:
    super().__init__(scope, construct_id, **kwargs)

    db_cluster_name = config.db_cluster_name

    sg_postgresql_client = aws_ec2.SecurityGroup(self, 'PostgreSQLClientSG',
      vpc=vpc,
      allow_all_outbound=True,
      description='security group for postgresql client',
    )
    cdk.Tags.of(sg_postgresql_client).add('Name', 'postgresql-client-sg')

    sg_postgresql_server = aws_ec2.SecurityGroup(self, 'PostgreSQLServerSG',
      vpc=vpc,
      allow_all_outbound=True,
      description='security group for postgresql',
    )
    sg_postgresql_server.add_ingress_rule(peer=sg_postgresql_client, connection=aws_ec2.Port.tcp(5432),
      description='postgresql-client-sg')
    sg_postgresql_server.add_ingress_rule(peer=sg_postgresql_server, connection=aws_ec2.Port.all_tcp(),
      description='postgresql-server-sg')
    cdk.Tags.of(sg_postgresql_server).add('Name', 'postgresql-server-sg')

    rds_subnet_group = aws_rds.SubnetGroup(self, 'PostgreSQLSubnetGroup',
      description='subnet group for postgresql',
      subnet_group_name=f'aurora-postgresql-{self.stack_name}',
      vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.subnet_type)),
      vpc=vpc
    )

    #XXX: In order to exclude punctuations when generating a password
    # use aws_secretsmanager.Secret instead of aws_rds.DatabaseSecret.
    # Othwerise, an error occurred such as:
    # "All characters of the desired type have been excluded"
    db_secret = aws_secretsmanager.Secret(self, 'DatabaseSecret',
      generate_secret_string=aws_secretsmanager.SecretStringGenerator(
        secret_string_template=json.dumps({"username": "postgres"}),
        generate_string_key="password",
        exclude_punctuation=True,
        password_length=config.db_password_length
      )
    )
    rds_credentials = aws_rds.Credentials.from_secret(db_secret)

    aurora_pg_version = _AURORA_PG_VERSION_MAP.get(
      config.db_engine_version,
      aws_rds.AuroraPostgresEngineVersion.of("18.3", "18")
    )
    rds_engine = aws_rds.DatabaseClusterEngine.aurora_postgres(version=aurora_pg_version)

    #XXX: https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Reference.ParameterGroups.html#AuroraPostgreSQL.Reference.Parameters.Cluster
    rds_cluster_param_group = aws_rds.ParameterGroup(self, 'AuroraPostgreSQLClusterParamGroup',
      engine=rds_engine,
      description=f'Custom cluster parameter group for aurora-postgresql{config.db_engine_version}',
      parameters={
        'log_min_duration_statement': '15000', # 15 sec
        'default_transaction_isolation': 'read committed',
        'client_encoding': 'UTF8'
      }
    )

    if config.db_serverless:
      # ---- Aurora Serverless v2 ----
      db_cluster = aws_rds.DatabaseCluster(self, 'Database',
        engine=rds_engine,
        credentials=rds_credentials,
        writer=aws_rds.ClusterInstance.serverless_v2("writer"),
        readers=[
          aws_rds.ClusterInstance.serverless_v2("reader",
            scale_with_writer=True
          )
        ],
        serverless_v2_min_capacity=config.db_serverless_min_acu,
        serverless_v2_max_capacity=config.db_serverless_max_acu,
        parameter_group=rds_cluster_param_group,
        cloudwatch_logs_retention=aws_logs.RetentionDays.THREE_DAYS,
        cluster_identifier=db_cluster_name,
        subnet_group=rds_subnet_group,
        backup=aws_rds.BackupProps(
          retention=cdk.Duration.days(config.db_backup_retention_days),
          preferred_window=config.db_backup_window
        ),
        security_groups=[sg_postgresql_server],
        vpc=vpc,
        vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.subnet_type))
      )
    else:
      # ---- Provisioned instances ----
      instance_class = _INSTANCE_CLASS_MAP.get(config.db_instance_class.lower(), aws_ec2.InstanceClass.R6G)
      instance_size = _INSTANCE_SIZE_MAP.get(config.db_instance_size.lower(), aws_ec2.InstanceSize.LARGE)

      #XXX: https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Reference.ParameterGroups.html#AuroraPostgreSQL.Reference.Parameters.Instance
      rds_db_param_group = aws_rds.ParameterGroup(self, 'AuroraPostgreSQLDBParamGroup',
        engine=rds_engine,
        description=f'Custom parameter group for aurora-postgresql{config.db_engine_version}',
        parameters={
          'log_min_duration_statement': '15000', # 15 sec
          'default_transaction_isolation': 'read committed'
        }
      )

      db_cluster = aws_rds.DatabaseCluster(self, 'Database',
        engine=rds_engine,
        credentials=rds_credentials,
        writer=aws_rds.ClusterInstance.provisioned("writer",
          instance_type=aws_ec2.InstanceType.of(instance_class, instance_size),
          parameter_group=rds_db_param_group,
          auto_minor_version_upgrade=False,
        ),
        readers=[
          aws_rds.ClusterInstance.provisioned("reader",
            instance_type=aws_ec2.InstanceType.of(instance_class, instance_size),
            parameter_group=rds_db_param_group,
            auto_minor_version_upgrade=False
          )
        ],
        parameter_group=rds_cluster_param_group,
        cloudwatch_logs_retention=aws_logs.RetentionDays.THREE_DAYS,
        cluster_identifier=db_cluster_name,
        subnet_group=rds_subnet_group,
        backup=aws_rds.BackupProps(
          retention=cdk.Duration.days(config.db_backup_retention_days),
          preferred_window=config.db_backup_window
        ),
        security_groups=[sg_postgresql_server],
        vpc=vpc,
        vpc_subnets=aws_ec2.SubnetSelection(subnet_type=resolve_subnet_type(config.subnet_type))
      )

    self.sg_rds_client = sg_postgresql_client
    self.database_secret = db_cluster.secret
    self.database = db_cluster


    cdk.CfnOutput(self, 'DBClusterEndpoint',
      value=db_cluster.cluster_endpoint.socket_address,
      export_name=f'{self.stack_name}-DBClusterEndpoint')
    cdk.CfnOutput(self, 'DBClusterReadEndpoint',
      value=db_cluster.cluster_read_endpoint.socket_address,
      export_name=f'{self.stack_name}-DBClusterReadEndpoint')
    cdk.CfnOutput(self, 'RDSClientSecurityGroupId',
      value=sg_postgresql_client.security_group_id,
      export_name=f'{self.stack_name}-RDSClientSecurityGroupId')
    cdk.CfnOutput(self, 'DBSecretName',
      value=db_cluster.secret.secret_name,
      export_name=f'{self.stack_name}-DBSecretName')
