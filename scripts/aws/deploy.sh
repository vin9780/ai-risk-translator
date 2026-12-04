#!/usr/bin/env bash
# Build the React app and deploy everything with CDK (first run: about 20 minutes).
#   ./scripts/aws/deploy.sh
#   ./scripts/aws/deploy.sh -c llmProvider=bedrock
source "$(dirname "$0")/_common.sh"
aws secretsmanager describe-secret --secret-id risk-translator/anthropic-api-key >/dev/null 2>&1 \
  || { echo "Store the Anthropic key first: ./scripts/aws/set_anthropic_key.sh"; exit 1; }

echo "== building the frontend (login settings come from config.json at runtime)"
(cd frontend && npm ci --no-audit --no-fund && VITE_AUTH_ENABLED= npm run build)

echo "== deploying (CDK asks before creating IAM permissions or security groups: answer y)"
(cd infra && cdk deploy "$@")

echo
echo "App:        $(out AppUrl)"
echo "Kafka:      Amazon MSK, created 8:00 weekdays, deleted 18:00. By hand: ./scripts/aws/msk.sh up|down|status"
echo "Next:       ./scripts/aws/run_task.sh ingest     (once: load the policy vectors)"
echo "Invite:     ./scripts/aws/invite_user.sh someone@example.com"
