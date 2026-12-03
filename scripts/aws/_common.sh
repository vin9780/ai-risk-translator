# Shared helpers for the AWS scripts (sourced, not run).
set -euo pipefail
export AWS_REGION="${AWS_REGION:-us-east-1}"
STACK="RiskTranslator"
cd "$(dirname "${BASH_SOURCE[0]}")/../.."          # repo root

# out AppUrl  ->  value of a CloudFormation output of the stack
out() {
  aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
