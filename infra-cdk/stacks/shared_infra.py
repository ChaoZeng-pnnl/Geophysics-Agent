"""
Shared Infrastructure Stack — SIP project.

Creates resources shared by all services in an environment:
- VPC lookup
- ECS Cluster with Service Connect namespace ("sip_sc")
- Internal Application Load Balancer
- ALB and ECS task Security Groups
- S3 Bucket for ALB access/connection logs
- HTTP:80 listener with default 404 response
  (HTTPS added when CERTIFICATE_ID is set in config)
"""

from aws_cdk import (
    Stack,
    Duration,
    Tags,
    RemovalPolicy,
    CfnOutput,
    aws_ec2 as ec2,
    aws_ecs as ecs,
    aws_elasticloadbalancingv2 as elbv2,
    aws_certificatemanager as acm,
    aws_s3 as s3,
    aws_servicediscovery as servicediscovery,
)
from constructs import Construct

from config import SharedInfraConfig


class SharedInfraStack(Stack):
    """
    Shared infrastructure stack — one per environment (dev, prod).

    Exports for service stacks:
        self.vpc, self.subnets, self.cluster, self.alb,
        self.listener, self.https_listener, self.alb_sg, self.ecs_sg
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: SharedInfraConfig,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.config = config

        self.vpc = ec2.Vpc.from_lookup(self, "Vpc", vpc_id=config.VPC_ID)
        # by_ids filters CDK's default PRIVATE_WITH_EGRESS selection, so
        # SUBNET_IDS must name Private-tier subnets — see the note in config.py.
        self.subnets = ec2.SubnetSelection(
            subnet_filters=[ec2.SubnetFilter.by_ids(config.SUBNET_IDS)]
        )

        self.cluster = ecs.Cluster(
            self,
            "EcsCluster",
            cluster_name=config.CLUSTER_NAME,
            vpc=self.vpc,
            enable_fargate_capacity_providers=True,
            container_insights_v2=ecs.ContainerInsights.ENHANCED,
        )

        self.service_connect_namespace = config.SERVICE_CONNECT_NAMESPACE
        self.cluster.add_default_cloud_map_namespace(
            name=self.service_connect_namespace,
            type=servicediscovery.NamespaceType.HTTP,
            use_for_service_connect=True,
        )

        self.alb_sg = ec2.SecurityGroup(
            self,
            "AlbSecurityGroup",
            vpc=self.vpc,
            description=f"Security group for SIP shared ALB ({config.ENV_NAME}) - internal only",
            allow_all_outbound=True,
        )

        for cidr in config.ALB_ALLOWED_CIDRS:
            self.alb_sg.add_ingress_rule(ec2.Peer.ipv4(cidr), ec2.Port.tcp(80), f"Allow HTTP from {cidr}")
            if config.CERTIFICATE_ID:
                self.alb_sg.add_ingress_rule(ec2.Peer.ipv4(cidr), ec2.Port.tcp(config.ALB_PORT), f"Allow HTTPS from {cidr}")

        for ip_cidr in config.ALB_ALLOWED_IPS:
            self.alb_sg.add_ingress_rule(ec2.Peer.ipv4(ip_cidr), ec2.Port.tcp(80), f"Allow HTTP from {ip_cidr}")
            if config.CERTIFICATE_ID:
                self.alb_sg.add_ingress_rule(ec2.Peer.ipv4(ip_cidr), ec2.Port.tcp(config.ALB_PORT), f"Allow HTTPS from {ip_cidr}")

        for prefix_list_id in config.ALB_ALLOWED_PREFIX_LIST_IDS:
            self.alb_sg.add_ingress_rule(ec2.Peer.prefix_list(prefix_list_id), ec2.Port.tcp(80))
            if config.CERTIFICATE_ID:
                self.alb_sg.add_ingress_rule(ec2.Peer.prefix_list(prefix_list_id), ec2.Port.tcp(config.ALB_PORT))

        self.ecs_sg = ec2.SecurityGroup(
            self,
            "EcsSecurityGroup",
            vpc=self.vpc,
            description=f"Shared security group for SIP ECS tasks ({config.ENV_NAME})",
            allow_all_outbound=True,
        )
        self.ecs_sg.add_ingress_rule(
            ec2.Peer.security_group_id(self.alb_sg.security_group_id),
            ec2.Port.all_tcp(),
            "Allow all TCP from ALB to ECS tasks",
        )
        # Separate CfnSecurityGroupIngress to avoid a CloudFormation self-reference cycle.
        ec2.CfnSecurityGroupIngress(
            self,
            "EcsTaskToTaskIngress",
            group_id=self.ecs_sg.security_group_id,
            source_security_group_id=self.ecs_sg.security_group_id,
            ip_protocol="tcp",
            from_port=0,
            to_port=65535,
            description="Allow all TCP between ECS tasks (Service Connect)",
        )

        self.alb_logs_bucket = s3.Bucket(
            self,
            "AlbLogsBucket",
            bucket_name=f"sip-alb-logs-{config.ENV_NAME.lower()}-{self.account}",
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            versioned=False,
            removal_policy=RemovalPolicy.RETAIN,
            auto_delete_objects=False,
            lifecycle_rules=[
                s3.LifecycleRule(id="DeleteOldLogs", enabled=True, expiration=Duration.days(90))
            ],
        )

        self.alb = elbv2.ApplicationLoadBalancer(
            self,
            "Alb",
            vpc=self.vpc,
            vpc_subnets=self.subnets,
            internet_facing=False,
            security_group=self.alb_sg,
            idle_timeout=Duration.minutes(5),
        )
        self.alb.log_access_logs(self.alb_logs_bucket, "access-logs")
        self.alb.log_connection_logs(self.alb_logs_bucket, "connection-logs")
        self.alb.set_attribute("routing.http2.enabled", "false")
        self.alb.set_attribute("idle_timeout.timeout_seconds", "3600")
        self.alb.set_attribute("routing.http.drop_invalid_header_fields.enabled", "false")

        default_404 = elbv2.ListenerAction.fixed_response(
            status_code=404,
            content_type="text/plain",
            message_body="Not Found — no service matched this path.",
        )

        if config.CERTIFICATE_ID and config.REDIRECT_HTTP_TO_HTTPS:
            # Rewrite the host, rather than preserving it with #{host}.
            #
            # The certificate covers DOMAIN_NAME only, so bouncing a request to
            # HTTPS on whatever hostname the client happened to use sends anyone
            # on the raw internal-sip-sh-...elb.amazonaws.com address to a URL
            # whose certificate name cannot match. Redirecting to DOMAIN_NAME
            # instead lands every client on the one name the certificate is
            # valid for, whichever address they started from.
            #
            # This does not remove the need for DNS: the client still has to
            # resolve DOMAIN_NAME to reach it. Until that record exists the
            # redirect fails at name resolution instead of at certificate
            # validation.
            http_default_action = elbv2.ListenerAction.redirect(
                host=config.DOMAIN_NAME or None,
                protocol="HTTPS",
                port=str(config.ALB_PORT),
                permanent=True,
            )
        else:
            http_default_action = default_404

        # Keep construct id "Listener" so its ARN export is stable across updates.
        self.listener = self.alb.add_listener(
            "Listener",
            port=80,
            protocol=elbv2.ApplicationProtocol.HTTP,
            default_action=http_default_action,
            open=False,
        )
        self.http_listener = self.listener

        self.https_listener = None
        if config.CERTIFICATE_ID:
            certificate_arn = (
                f"arn:aws:acm:{self.region}:{self.account}:"
                f"certificate/{config.CERTIFICATE_ID}"
            )
            self.certificate = acm.Certificate.from_certificate_arn(
                self, "AlbCertificate", certificate_arn
            )
            self.https_listener = self.alb.add_listener(
                "HttpsListener",
                port=config.ALB_PORT,
                protocol=elbv2.ApplicationProtocol.HTTPS,
                certificates=[self.certificate],
                ssl_policy=elbv2.SslPolicy.RECOMMENDED_TLS,
                default_action=default_404,
                open=False,
            )

        Tags.of(self).add("Environment", config.ENV_NAME)
        Tags.of(self).add("ManagedBy", "CDK")
        Tags.of(self).add("Project", "sip-mvp")

        CfnOutput(
            self, "AlbDnsName",
            value=self.alb.load_balancer_dns_name,
            description="ALB DNS Name - internal only",
            export_name=f"sip-{config.ENV_NAME.lower()}-alb-dns",
        )
        CfnOutput(
            self, "ClusterName",
            value=self.cluster.cluster_name,
            description="ECS Cluster Name",
            export_name=f"sip-{config.ENV_NAME.lower()}-cluster-name",
        )
        CfnOutput(
            self, "AlbLogsBucketName",
            value=self.alb_logs_bucket.bucket_name,
            description="S3 Bucket for ALB access and connection logs",
            export_name=f"sip-{config.ENV_NAME.lower()}-alb-logs-bucket",
        )
