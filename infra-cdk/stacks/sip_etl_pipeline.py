"""
SIP ETL Pipeline Stack.

The ingest path, end to end:

    frontend --put--> landing bucket --event--> ETL Lambda --put--> processed bucket

Both buckets exist already and are imported, not created: this stack adds the
notification and the permissions between them. Because they are imported,
anything bucket-level — versioning, lifecycle — is outside this stack; the
lifecycle rules live in bucket-policies/ and are applied with the CLI.

The landing bucket is never written by the pipeline itself — raw uploads are
immutable, which is why the Lambda gets read-only access to it and write access
only to the processed bucket.

Only object suffixes the pipeline understands raise events. The frontend writes
a `<key>.meta.json` sidecar before the data file, and .json is deliberately not
in the trigger list, so exactly one event fires per upload and the sidecar is
already in place when the function runs.
"""

from aws_cdk import (
    CfnOutput,
    Duration,
    Stack,
    aws_ecr as ecr,
    aws_iam as iam,
    aws_glue as glue,
    aws_lambda as lambda_,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
    aws_sqs as sqs,
)
from constructs import Construct

from config import EtlPipelineConfig

# Object suffixes that carry data. The sidecar (.meta.json) is not here on
# purpose — it must not trigger a run of its own.
DATA_SUFFIXES = (".csv", ".xlsx", ".xls")

# Prefixes, one per table. These mirror etl/schema.py; the two must agree.
RUNS_PREFIX = "sip_runs"
SWEEPS_PREFIX = "sip_sweeps"
MONITORING_PREFIX = "monitoring"
SPECTRA_PREFIX = "sip_spectra"
DIGITIZED_SERIES_PREFIX = "digitized_series"

# Glue column types for each table. Nested values are carried as JSON strings
# so the schema stays flat and stable — Athena reads them with json_extract.
_RUN_COLUMNS = [
    ("run_id", "string"), ("series", "string"), ("kind", "string"),
    ("format", "string"), ("etl_version", "string"), ("ingested_at", "timestamp"),
    ("part_key", "string"), ("original_filename", "string"), ("raw_uri", "string"),
    ("sha256", "string"), ("measured_at", "timestamp"),
    ("instrument_name", "string"), ("instrument_version", "string"),
    ("instrument_instance", "string"), ("operator", "string"),
    ("column_id", "string"), ("condition", "string"), ("replicate", "int"),
    ("user_comment", "string"),
    ("inferred_fields", "string"), ("n_rows", "bigint"), ("loop_ids", "string"),
    ("n_frequencies", "bigint"), ("freq_min_hz", "double"), ("freq_max_hz", "double"),
    ("conditions", "string"), ("variables", "string"), ("time_column", "string"),
    ("time_basis", "string"), ("n_input_rows", "bigint"),
    ("n_excluded_rows", "bigint"), ("exclusions", "string"),
    ("exclusions_truncated", "boolean"), ("warnings", "string"),
]

_SWEEP_COLUMNS = [
    ("loop", "int"), ("frequency_hz", "double"), ("magnitude_ratio", "double"),
    ("phase_rad", "double"), ("phase_deg", "double"), ("phase_mrad", "double"),
    ("impedance_real_ohm", "double"), ("impedance_imag_ohm", "double"),
    ("admittance_real_s", "double"), ("admittance_imag_s", "double"),
    ("timestamp_sec", "double"),
]

_MONITORING_COLUMNS = [
    ("timestamp", "timestamp"), ("time_value", "double"), ("sample_id", "string"),
    ("variable", "string"), ("value", "double"), ("unit", "string"),
]


# Digitized data. These two prefixes are written by the ingest pipeline for
# material read off published figures, and they carry the digitization method
# per point: Athena queries that mix hand-placed and cleanly-read markers
# without filtering on it will understate their own uncertainty.
_SPECTRA_COLUMNS = [
    ("series_key", "string"), ("stage", "string"),
    ("frequency_hz", "double"), ("sigma_imag", "double"),
    ("sigma_real_level", "double"),
    ("digitization_method", "string"), ("marker_pixels", "double"),
]

_DIGITIZED_SERIES_COLUMNS = [
    ("series_key", "string"), ("x_name", "string"),
    ("x_value", "double"), ("value", "double"),
    ("digitization_method", "string"), ("marker_pixels", "double"),
]


class SipEtlPipelineStack(Stack):
    """Landing bucket, processed bucket, and the Lambda between them."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        config: EtlPipelineConfig,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.config = config

        # -- Buckets --------------------------------------------------------
        # Both buckets are created and owned outside this stack, so they are
        # imported rather than declared: CloudFormation must not try to create
        # a bucket that exists, and must never be in a position to delete one
        # holding submitted data.
        self.landing_bucket = s3.Bucket.from_bucket_name(
            self, "LandingBucket", config.LANDING_BUCKET_NAME
        )
        self.processed_bucket = s3.Bucket.from_bucket_name(
            self, "ProcessedBucket", config.PROCESSED_BUCKET_NAME
        )

        # -- Dead-letter queue ----------------------------------------------
        # A file that cannot be ingested must not vanish: the event lands here
        # with the object key, so a failed upload can be diagnosed and replayed.
        self.dlq = sqs.Queue(
            self,
            "IngestDlq",
            queue_name=f"{config.FUNCTION_NAME}-dlq",
            retention_period=Duration.days(14),
            enforce_ssl=True,
        )

        # -- Function -------------------------------------------------------
        repo = ecr.Repository.from_repository_name(self, "EtlRepo", config.ECR_REPO_NAME)
        self.function = lambda_.DockerImageFunction(
            self,
            "IngestFunction",
            function_name=config.FUNCTION_NAME,
            code=lambda_.DockerImageCode.from_ecr(repo, tag_or_digest=config.IMAGE_TAG),
            memory_size=config.MEMORY_MB,
            timeout=Duration.seconds(config.TIMEOUT_SECONDS),
            environment={
                "SIP_PROCESSED_URI": f"s3://{config.PROCESSED_BUCKET_NAME}",
                "LOG_LEVEL": config.LOG_LEVEL,
            },
            dead_letter_queue=self.dlq,
            retry_attempts=config.RETRY_ATTEMPTS,
            description="Extracts, validates and stores uploaded SIP data",
        )

        # Read the upload and its sidecar; write only the clean output. The
        # pipeline never modifies what the user submitted, and cannot: it has
        # no write action on the landing bucket at all.
        self.function.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject"],
                resources=[
                    f"arn:aws:s3:::{config.LANDING_BUCKET_NAME}/{config.UPLOAD_PREFIX}*"
                ],
            )
        )
        self.function.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
                resources=[
                    f"arn:aws:s3:::{config.PROCESSED_BUCKET_NAME}",
                    f"arn:aws:s3:::{config.PROCESSED_BUCKET_NAME}/*",
                ],
            )
        )

        for suffix in DATA_SUFFIXES:
            self.landing_bucket.add_event_notification(
                s3.EventType.OBJECT_CREATED,
                s3n.LambdaDestination(self.function),
                s3.NotificationKeyFilter(prefix=config.UPLOAD_PREFIX, suffix=suffix),
            )

        # -- Glue catalog ---------------------------------------------------
        # Partition projection rather than a crawler: a file is queryable the
        # instant the ETL writes it, with no schedule to wait for and nothing
        # to re-run when a new partition appears.
        #
        # Only the measurement date is a partition. `series` stays an ordinary
        # column because projecting an unbounded string requires Athena's
        # `injected` type, which forces every query to filter on it and makes
        # "list everything" impossible to express.
        self.database = glue.CfnDatabase(
            self,
            "SipDatabase",
            catalog_id=self.account,
            database_input=glue.CfnDatabase.DatabaseInputProperty(
                name=config.GLUE_DATABASE,
                description="Clean SIP data written by the ingest pipeline",
            ),
        )

        for table_name, prefix, columns in (
            ("sip_runs", RUNS_PREFIX, _RUN_COLUMNS),
            ("sip_sweeps", SWEEPS_PREFIX, _SWEEP_COLUMNS),
            ("monitoring", MONITORING_PREFIX, _MONITORING_COLUMNS),
            ("sip_spectra", SPECTRA_PREFIX, _SPECTRA_COLUMNS),
            ("digitized_series", DIGITIZED_SERIES_PREFIX, _DIGITIZED_SERIES_COLUMNS),
        ):
            table = glue.CfnTable(
                self,
                f"Table{table_name.title().replace('_', '')}",
                catalog_id=self.account,
                database_name=config.GLUE_DATABASE,
                table_input=glue.CfnTable.TableInputProperty(
                    name=table_name,
                    table_type="EXTERNAL_TABLE",
                    parameters={
                        "classification": "parquet",
                        "EXTERNAL": "TRUE",
                        "projection.enabled": "true",
                        "projection.dt.type": "date",
                        "projection.dt.format": "yyyy-MM-dd",
                        # 1970 covers the partition undated runs land in.
                        "projection.dt.range": "1970-01-01,NOW",
                        "projection.dt.interval": "1",
                        "projection.dt.interval.unit": "DAYS",
                        "storage.location.template": (
                            f"s3://{config.PROCESSED_BUCKET_NAME}/{prefix}/dt=${{dt}}"
                        ),
                    },
                    partition_keys=[
                        glue.CfnTable.ColumnProperty(name="dt", type="string")
                    ],
                    storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                        location=f"s3://{config.PROCESSED_BUCKET_NAME}/{prefix}/",
                        input_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                        output_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
                        serde_info=glue.CfnTable.SerdeInfoProperty(
                            serialization_library="org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
                        ),
                        columns=[
                            glue.CfnTable.ColumnProperty(name=n, type=t) for n, t in columns
                        ],
                    ),
                ),
            )
            table.add_dependency(self.database)

        # -- Outputs --------------------------------------------------------
        CfnOutput(
            self, "LandingBucketName",
            value=self.landing_bucket.bucket_name,
            description="Bucket the frontend uploads into",
            export_name=f"sip-{config.ENV_NAME.lower()}-landing-bucket",
        )
        CfnOutput(
            self, "ProcessedBucketName",
            value=self.processed_bucket.bucket_name,
            description="Bucket holding clean datasets (SIP_PROCESSED_URI)",
            export_name=f"sip-{config.ENV_NAME.lower()}-processed-bucket",
        )
        CfnOutput(
            self, "GlueDatabase",
            value=config.GLUE_DATABASE,
            description="Athena database over the processed data",
        )
        CfnOutput(
            self, "IngestDlqUrl",
            value=self.dlq.queue_url,
            description="Dead-letter queue for uploads that failed to ingest",
        )
