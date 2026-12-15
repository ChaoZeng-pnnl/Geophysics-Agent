#!/usr/bin/env bash
# Deploy the Langfuse v3 stacks into account 096429910977 / us-west-2.
#
# This host has no system node/npm, so the CDK CLI lives in a local toolchain
# directory. Point LANGFUSE_CDK_TOOLCHAIN at it, or re-create one with:
#
#   mkdir -p ~/langfuse-toolchain && cd ~/langfuse-toolchain
#   curl -fsSL -o node.tar.xz \
#     https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz
#   tar xf node.tar.xz && mv node-v22.14.0-linux-x64 node
#   PATH=$PWD/node/bin:$PATH npm install -g --prefix $PWD/npm-global aws-cdk
#
# Then:  LANGFUSE_CDK_TOOLCHAIN=~/langfuse-toolchain ./deploy.sh
#
# Deploy order is handled by CDK from the inter-stack dependencies. Expect
# 30-45 minutes: Aurora and ElastiCache dominate.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLCHAIN="${LANGFUSE_CDK_TOOLCHAIN:?set LANGFUSE_CDK_TOOLCHAIN to the dir holding node/ and npm-global/}"

export PATH="$TOOLCHAIN/node/bin:$TOOLCHAIN/npm-global/bin:$SCRIPT_DIR/.venv/bin:$PATH"
# Python 3.11 needs its shared library on the path on this cluster.
export LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:${LD_LIBRARY_PATH:-}
export AWS_PROFILE="${AWS_PROFILE:-geophysics-admin}"
export AWS_REGION=us-west-2 AWS_DEFAULT_REGION=us-west-2
export CDK_DEFAULT_ACCOUNT=096429910977 CDK_DEFAULT_REGION=us-west-2

command -v cdk >/dev/null || { echo "ERROR: cdk CLI not found under $TOOLCHAIN"; exit 1; }

cd "$SCRIPT_DIR"
exec cdk deploy --all --require-approval never --concurrency 3 "$@"
