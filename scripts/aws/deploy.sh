#!/usr/bin/env bash
# Build the React app and deploy everything with CDK (first run: about 20 minutes).
#   ./scripts/aws/deploy.sh                      Kafka in a container (default, pennies a day)
#   ./scripts/aws/deploy.sh -c kafka=msk         Amazon MSK instead (~$2.20/day, runs 24/7: test, then redeploy
#                                                without it to delete the cluster)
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
echo "Kafka:      $(out KafkaMode)"
if [ "$(out KafkaMode)" = "msk" ]; then
  echo "            MSK costs ~\$2.20/day around the clock. Remove it: ./scripts/aws/deploy.sh"
fi
echo "Next:       ./scripts/aws/run_task.sh ingest     (once: load the policy vectors)"
echo "Invite:     ./scripts/aws/invite_user.sh someone@example.com"
