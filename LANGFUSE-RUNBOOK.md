# Langfuse Runbook — account 096429910977 (`geophysics-admin`)

Operational notes for the self-hosted Langfuse that the SIP agent traces into.
Written 2026-09-03 after restoring the deployment from a total outage. The
reference deployment referred to throughout is `dvzaicsm-aoss`
(account 678292441952), which runs the same CDK code.

## Current state

| Thing | Value |
|---|---|
| UI / API | `http://internal-Langfu-LoadB-CCr46z2xpczC-307783053.us-west-2.elb.amazonaws.com` |
| Langfuse version | **3.224.4**, web and worker |
| ClickHouse | 24.12.3.47 |
| ECS cluster | `langfuse` — services `langfuse_web`, `langfuse_worker`, `clickhouse` |
| Agent secret | `arn:aws:secretsmanager:us-west-2:096429910977:secret:sip-langfuse-iMkyyy` |
| Langfuse project | "Geophysics Agent" in org "PNNL" |

CDK lives in `langfuse-cdk/` (Langfuse itself) and `infra-cdk/` (the SIP agent
that traces into it).

---

## 1. Never use a floating image tag

`langfuse-cdk/config/config.py` → `ecr_repositories` pins **exact** versions.

This is not cosmetic. The config used to say `"tag": "3"`. The reference account
mirrored that tag on 2026-07-30 and got 3.224.4; this account mirrored the same
tag on 2026-09-01 and got 3.225.6. 3.225.6 adds ClickHouse migration
`0039_create_events_full`, which requires ClickHouse 25.x syntax —
`INDEX ... TYPE text(tokenizer = splitByNonAlpha)` and
`SETTINGS enable_full_text_index = 1`. ClickHouse 24.12.3.47 has neither. The
migration failed, and the whole deployment went down for two days.

**Langfuse and ClickHouse versions are coupled. Never bump one without the other.**
To move past 3.224.4, bump ClickHouse to 25.x in the same change and test it.

## 2. Re-mirroring an image does NOT restart a service

This one cost a full debugging round. The task definitions reference ECR
`:latest` as a literal string. Pushing a new image to that tag changes nothing
CloudFormation can see — no template diff, no new task definition, no restart.
The service keeps running whatever container it started with, possibly for days.

That is exactly what happened after the 3.224.4 mirror: `langfuse_web` picked it
up only because its stack had rolled back and was being recreated anyway, while
`langfuse_worker` quietly kept running 3.225.6 and rejected every single event
with `Table default.events_full does not exist`. Traces returned HTTP 200 and
then vanished.

**After changing the pinned tag, always force both services:**

```bash
export PATH=/share/apps/awscli/v2/2.0.0/bin:$PATH AWS_PROFILE=geophysics-admin AWS_REGION=us-west-2
aws ecs update-service --cluster langfuse --service langfuse_web    --force-new-deployment
aws ecs update-service --cluster langfuse --service langfuse_worker --force-new-deployment
aws ecs wait services-stable --cluster langfuse --services langfuse_web langfuse_worker
```

Then confirm what is actually running — do not trust the stack status:

```bash
aws ecs describe-tasks --cluster langfuse \
  --tasks $(aws ecs list-tasks --cluster langfuse --service-name langfuse_worker --query 'taskArns[0]' --output text) \
  --query 'tasks[0].{started:startedAt,digest:containers[0].imageDigest}'
```

Known-good digests for 3.224.4:

- `langfuse-web`    `sha256:a9cd6336f54222200db1e1d7abbf8986d2c8a5181f6cec6ffb774e2cb6395594`
- `langfuse-worker` `sha256:e2eb5342a75e935f6c060b1280d69c12027395dddd9d0ec1bdb477af67b8d49d`

## 3. Recovering a dirty ClickHouse migration

Symptom — `langfuse_web` crash-loops before binding a port, and the CloudFormation
stack eventually fails with `"Exceeded attempts to wait" (NotStabilized)`:

```
error: Dirty database version 39. Fix and force version.
Applying clickhouse migrations failed.
```

golang-migrate marks a row dirty, applies the migration, then marks it clean. A
failed migration leaves the dirty row behind and every later start refuses to
proceed. Its ClickHouse driver reads
`SELECT version, dirty FROM schema_migrations ORDER BY sequence DESC LIMIT 1`
and "forces" a version by inserting a row, so the fix is one INSERT:

```sql
INSERT INTO schema_migrations (version, dirty, sequence)
VALUES (37, 0, toUnixTimestamp64Nano(now64(9)));
```

**Force to the highest migration the running image actually ships, not the
highest that was applied.** Langfuse reads the *down* file for the recorded
version, so a version its image does not contain fails with
`no migration found for version 38: read down for version 38 ... file does not exist`.
3.224.4 ships up to 0037. Forcing to 37 is safe even though 0038 did apply,
because 0038 is `CREATE TABLE IF NOT EXISTS observations_batch_staging` — a
no-op if re-run.

To reach ClickHouse, run a one-shot Fargate task in the `langfuse` cluster:

- subnets `subnet-07ce354bd04ec59cd`, `subnet-0889800129015d693`
- security group **`sg-0ae6812e080bf34d1`** (the client SG; ClickHouse's own SGs
  are not allowed to reach it)
- host `clickhouse.langfuse.local:9000`, user `clickhouse`

## 4. The agent must be allowed through the ALB security group

SIP ECS tasks run under `sg-06db3346f5b96d468`
(`sip-shared-infra-dev-EcsSecurityGroup`) in `10.15.228.0/26` and
`10.15.228.64/26`. None of `alb_allowed_cidrs` covers those ranges, so without
an explicit rule the ALB security group drops the agent's traces before any
listener sees them — silently, with no error anywhere.

That SG is listed in `alb_allowed_security_group_ids` in
`langfuse-cdk/config/config.py`. Keep it there. The reference account grants the
equivalent `dvz-shared-infra-dev-EcsSecurityGroup` on its Langfuse ALB.

## 5. Set both LANGFUSE_BASE_URL and LANGFUSE_HOST

`Agentic-systems/requirements.txt` allows `langfuse>=3.0,<5.0`, and that range
straddles a rename:

- **3.x** reads only `LANGFUSE_HOST`
- **4.x** prefers `LANGFUSE_BASE_URL`, keeping `LANGFUSE_HOST` as a deprecated fallback

With only one of them set, an install that resolves to the other major silently
falls back to `https://cloud.langfuse.com` and ships traces off-site with keys
that only exist on the internal instance. Set **both** — in `Chao_TEST/.env` for
local runs, and in the Secrets Manager secret for the deployed agent.

The secret holds four fields, all injected as ECS task secrets by
`infra-cdk/stacks/sip_agent_backend.py`: `LANGFUSE_SECRET_KEY`,
`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_BASE_URL`, `LANGFUSE_HOST`.

## 6. Credentials belong in `secrets`, not `environment`

`SecretValue.unsafe_unwrap()` resolves a secret at synth time and bakes the
literal into the deployed task definition, readable by anyone with
`ecs:DescribeTaskDefinition`. The CloudFormation *template* looks safe — it
contains a `{{resolve:secretsmanager:...}}` directive — but CloudFormation
resolves that at deploy time, so the rendered task definition holds plaintext.

Use `aws_ecs.Secret.from_secrets_manager(secret, "field")` and pass it via
`secrets=`, which stores only the ARN and has the ECS agent fetch the value at
container start. CDK grants the execution role `secretsmanager:GetSecretValue`
automatically.

**Done 2026-09-03.** All three task definitions (`clickhouse`, `langfuse-web`,
`langfuse-worker`) now carry `CLICKHOUSE_DB` / `CLICKHOUSE_USER` /
`CLICKHOUSE_PASSWORD` as ECS secrets. Getting there needed two structural fixes,
both now in the CDK — see sections 7 and 8, because they will bite again.

**Still outstanding:** the web and worker task definitions build `DATABASE_URL`
by string-formatting the Aurora password into a connection string, so the
Postgres password remains readable in both. Fixing it means switching Langfuse
to its discrete `DATABASE_HOST` / `DATABASE_USERNAME` / `DATABASE_PASSWORD` /
`DATABASE_NAME` variables and passing the password via `secrets=`.

---

## 7. Task definitions are decoupled from services by family

ECS task definitions are immutable: any edit replaces the resource and changes
its ARN. That ARN used to be a CloudFormation export consumed by the matching
service stack, so *every* task-definition change failed with:

```
Update canceled. Cannot update export
LangfuseDevClickhouseECSTaskStack:ExportsOutputRefClickhouseTaskDef... as it is
in use by LangfuseDevClickhouseECSServiceStack.
```

The service stacks now override the CloudFormation `TaskDefinition` property to
the **family** name (`clickhouse`, `langfuse-web`, `langfuse-worker`) instead of
the revision ARN, so the revision never crosses a stack boundary.

**Consequence, and it is the same trap as section 2:** ECS resolves a family to a
concrete revision *when the service is updated*, and stores that revision.
Deploying a task stack creates a new revision but does **not** move the service,
and `--force-new-deployment` re-runs the revision the service already has. To
actually adopt a new revision:

```bash
aws ecs update-service --cluster langfuse --service langfuse_web --task-definition langfuse-web
```

Naming the family (no `:revision`) re-resolves to the latest ACTIVE revision.

## 8. ClickHouse must stop before it starts — it cannot roll

ClickHouse is a single task holding an exclusive lock on one EFS volume. Under
the ECS default (min 50% / max 200%) a redeploy starts the replacement while the
old task still holds that lock, so the new task dies instantly with **exit code
76** (`CANNOT_OPEN_FILE`) and the service flaps indefinitely, never converging.
The old task keeps serving throughout, so Langfuse looks healthy while the
rollout is silently stuck.

The service is now configured `minimumHealthyPercent=0`, `maximumPercent=100`,
with `AvailabilityZoneRebalancing: DISABLED` — AZ rebalancing refuses any
`maximumPercent <= 100`, and there is nothing to rebalance for a single
EFS-pinned task. Both are set in `cdk_stacks/ecs_fargate_service_clickhouse.py`;
the second goes through a `CfnService` property override because aws-cdk-lib
2.177.0 does not expose it on the L2 construct.

**If a ClickHouse rollout is already stuck**, changing the config will not rescue
it — the failing deployment persists. Drain and restart, accepting ~2 minutes of
ClickHouse downtime:

```bash
aws ecs update-service --cluster langfuse --service clickhouse --desired-count 0
aws ecs wait services-stable --cluster langfuse --services clickhouse
aws ecs update-service --cluster langfuse --service clickhouse --desired-count 1 --task-definition clickhouse
aws ecs wait services-stable --cluster langfuse --services clickhouse
```

Note the bundled CLI at `/share/apps/awscli/v2/2.0.0` is old enough to reject
`--availability-zone-rebalancing`; make that change through CDK, not the CLI.

---

## Verifying a fix end to end

Do not stop at "the stack deployed" — that was true while the worker was
dropping every event. Send a real request and confirm the trace lands:

```bash
cd /rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST && set -a && . ./.env && set +a
curl -sSk -X POST https://internal-sip-sh-Alb16-YRiKbKwHdLbE-875877272.us-west-2.elb.amazonaws.com/agent/query -H 'Content-Type: application/json' -d '{"query":"Reply with the single word: pong.","thread_id":"verify"}'
sleep 45
curl -sS -u "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" "$LANGFUSE_BASE_URL/api/public/traces?limit=3"
```

If traces stay at zero, check the **worker** log group
(`LangfuseDevWorkerECSTaskStack-...`) for ClickHouse write errors. The web
service accepting an event and the worker persisting it are separate failures.
