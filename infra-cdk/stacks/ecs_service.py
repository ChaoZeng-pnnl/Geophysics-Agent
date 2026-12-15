"""
ECS Service Stack.

Creates an individual ECS Fargate service that attaches to the shared
infrastructure (ALB, ECS Cluster, Security Groups, Service Connect namespace).

Each service gets:
- Fargate Task Definition pulling from its own ECR repo (tag=latest)
- Fargate Service in the shared cluster with Service Connect enabled
- ALB Target Group with health checks
- ALB Listener Rule with path-based routing
- Request-count autoscaling

To add a new service: create a ServiceConfig subclass in config.py and
instantiate this stack (or a subclass) in app.py.
"""

from aws_cdk import (
    Stack,
    Duration,
    Tags,
    CfnOutput,
    aws_ecs as ecs,
    aws_ecr as ecr,
    aws_iam as iam,
    aws_elasticloadbalancingv2 as elbv2,
    aws_logs as logs,
)
from constructs import Construct

from config import ServiceConfig
from .shared_infra import SharedInfraStack


class EcsServiceStack(Stack):
    """ECS Service stack — one per service per environment."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: ServiceConfig,
        shared_infra: SharedInfraStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.config = config

        ecr_repo = ecr.Repository.from_repository_name(self, "EcrRepo", config.ECR_REPO_NAME)

        task_role = None
        if config.TASK_ROLE_NAME:
            task_role = iam.Role(
                self,
                "TaskRole",
                role_name=config.TASK_ROLE_NAME,
                assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
                description=f"ECS task role for {config.SERVICE_NAME}",
            )

        task_definition = ecs.FargateTaskDefinition(
            self,
            "TaskDef",
            cpu=config.CONTAINER_CPU,
            memory_limit_mib=config.CONTAINER_MEMORY,
            task_role=task_role,
        )

        container = task_definition.add_container(
            "Container",
            image=ecs.ContainerImage.from_ecr_repository(ecr_repo, tag="latest"),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix=config.SERVICE_NAME,
                mode=ecs.AwsLogDriverMode.NON_BLOCKING,
                log_retention=logs.RetentionDays.ONE_WEEK,
            ),
            environment={
                "SERVICE_NAME": config.SERVICE_NAME,
                "PORT": str(config.CONTAINER_PORT),
                "ENV": config.ENV_NAME,
                **config.CONTAINER_ENV,
            },
        )

        sc_port_name = f"{config.SERVICE_NAME}-{config.CONTAINER_PORT}"
        container.add_port_mappings(
            ecs.PortMapping(
                name=sc_port_name,
                container_port=config.CONTAINER_PORT,
                protocol=ecs.Protocol.TCP,
            )
        )

        self.service = ecs.FargateService(
            self,
            "Service",
            service_name=config.ECS_SERVICE_NAME,
            cluster=shared_infra.cluster,
            task_definition=task_definition,
            desired_count=config.MIN_TASKS,
            min_healthy_percent=50,
            max_healthy_percent=200,
            security_groups=[shared_infra.ecs_sg],
            vpc_subnets=shared_infra.subnets,
            health_check_grace_period=Duration.seconds(300),
            capacity_provider_strategies=[
                ecs.CapacityProviderStrategy(capacity_provider="FARGATE", weight=1, base=1)
            ],
            enable_execute_command=True,
            circuit_breaker=ecs.DeploymentCircuitBreaker(enable=True, rollback=True),
        )

        sc_dns_name = config.SERVICE_CONNECT_DNS_NAME or config.SERVICE_NAME
        self.service.enable_service_connect(
            namespace=shared_infra.service_connect_namespace,
            services=[
                ecs.ServiceConnectService(
                    port_mapping_name=sc_port_name,
                    dns_name=sc_dns_name,
                    port=config.CONTAINER_PORT,
                )
            ],
            log_driver=ecs.LogDrivers.aws_logs(
                stream_prefix=f"{config.SERVICE_NAME}-sc",
                mode=ecs.AwsLogDriverMode.NON_BLOCKING,
                log_retention=logs.RetentionDays.ONE_WEEK,
            ),
        )

        self.target_group = elbv2.ApplicationTargetGroup(
            self,
            "TargetGroup",
            vpc=shared_infra.vpc,
            port=config.CONTAINER_PORT,
            protocol=elbv2.ApplicationProtocol.HTTP,
            targets=[self.service],
            health_check=elbv2.HealthCheck(
                protocol=elbv2.Protocol.HTTP,
                path=config.HEALTH_CHECK_PATH,
                interval=Duration.seconds(config.HEALTH_CHECK_INTERVAL),
                timeout=Duration.seconds(5),
                healthy_threshold_count=2,
                unhealthy_threshold_count=10,
            ),
            deregistration_delay=Duration.seconds(30),
            target_type=elbv2.TargetType.IP,
        )

        if config.STICKINESS_COOKIE_NAME:
            self.target_group.enable_cookie_stickiness(
                duration=Duration.hours(1),
                cookie_name=config.STICKINESS_COOKIE_NAME,
            )

        # Path routing lives on the HTTPS listener whenever there is one.
        #
        # An ALB evaluates listener rules before the listener's default action,
        # so a forwarding rule on HTTP:80 would win against the 80 -> 443
        # redirect and keep serving that path in plain HTTP. Registering only on
        # HTTPS leaves nothing on :80 to match, so every request falls through
        # to the redirect and the service is reachable over TLS only.
        #
        # Without a certificate there is no HTTPS listener to attach to, and the
        # HTTP rule is the only thing making the service reachable at all — so
        # it is still created in that case.
        https_listener = getattr(shared_infra, "https_listener", None)
        if https_listener is not None:
            elbv2.ApplicationListenerRule(
                self,
                "HttpsListenerRule",
                listener=https_listener,
                priority=config.ROUTING_PRIORITY,
                conditions=[elbv2.ListenerCondition.path_patterns(config.PATH_PATTERN)],
                target_groups=[self.target_group],
            )
        else:
            elbv2.ApplicationListenerRule(
                self,
                "ListenerRule",
                listener=shared_infra.listener,
                priority=config.ROUTING_PRIORITY,
                conditions=[elbv2.ListenerCondition.path_patterns(config.PATH_PATTERN)],
                target_groups=[self.target_group],
            )

        scaling = self.service.auto_scale_task_count(
            min_capacity=config.MIN_TASKS,
            max_capacity=config.MAX_TASKS,
        )
        scaling.scale_on_request_count(
            "RequestScaling",
            requests_per_target=config.REQUESTS_PER_TARGET,
            target_group=self.target_group,
            scale_in_cooldown=Duration.seconds(config.SCALE_IN_COOLDOWN),
            scale_out_cooldown=Duration.seconds(config.SCALE_OUT_COOLDOWN),
        )

        Tags.of(self).add("Service", config.SERVICE_NAME)
        Tags.of(self).add("Environment", config.ENV_NAME)
        Tags.of(self).add("Project", "sip-mvp")
        Tags.of(task_definition).add("Service", config.SERVICE_NAME)
        Tags.of(self.service).add("Service", config.SERVICE_NAME)

        CfnOutput(self, "EcrRepositoryUri", value=ecr_repo.repository_uri, description=f"ECR URI for {config.SERVICE_NAME}")
        CfnOutput(self, "ServiceName", value=self.service.service_name, description=f"ECS service name for {config.SERVICE_NAME}")
        CfnOutput(self, "PathPattern", value=", ".join(config.PATH_PATTERN), description=f"ALB path pattern for {config.SERVICE_NAME}")
