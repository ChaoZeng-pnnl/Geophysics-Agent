#!/usr/bin/env bash
# Deploy the SIP stacks into account 096429910977 / us-west-2.
#
# Usage:
#   LANGFUSE_CDK_TOOLCHAIN=~/langfuse-toolchain ./deploy.sh                    # everything
#   LANGFUSE_CDK_TOOLCHAIN=~/langfuse-toolchain ./deploy.sh sip-shared-infra-dev --exclusively
#
# Deploy order is handled by CDK from the stack dependencies: every service
# stack declares add_dependency(shared_infra), so --all does the right thing.
#
# This host has no system node/npm; the CDK CLI lives in a local toolchain dir
# (the same one langfuse-cdk/deploy.sh uses). Recreate it with:
#
#   mkdir -p ~/langfuse-toolchain && cd ~/langfuse-toolchain
#   curl -fsSL -o node.tar.xz \
#     https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz
#   tar xf node.tar.xz && mv node-v22.14.0-linux-x64 node
#   PATH=$PWD/node/bin:$PATH npm install -g --prefix $PWD/npm-global aws-cdk
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLCHAIN="${LANGFUSE_CDK_TOOLCHAIN:?set LANGFUSE_CDK_TOOLCHAIN to the dir holding node/ and npm-global/}"

export PATH="$TOOLCHAIN/node/bin:$TOOLCHAIN/npm-global/bin:$SCRIPT_DIR/.venv/bin:$PATH"
export AWS_PROFILE="${AWS_PROFILE:-geophysics-admin}"
export AWS_REGION=us-west-2 AWS_DEFAULT_REGION=us-west-2
export CDK_DEFAULT_ACCOUNT=096429910977 CDK_DEFAULT_REGION=us-west-2

command -v cdk >/dev/null || { echo "ERROR: cdk CLI not found under $TOOLCHAIN"; exit 1; }

cd "$SCRIPT_DIR"

if [ "$#" -eq 0 ]; then
  set -- --all
fi

exec cdk deploy "$@" --require-approval never
