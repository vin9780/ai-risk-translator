#!/usr/bin/env bash
# Amazon MSK by hand. The scheduler already creates it at 8:00 on weekdays and deletes it at 18:00.
#   ./scripts/aws/msk.sh up        create it now (~25-35 min; ~$0.09/hour while it exists)
#   ./scripts/aws/msk.sh down      delete it now
#   ./scripts/aws/msk.sh status    is it there, and is it ready?
source "$(dirname "$0")/_common.sh"
MSK_STACK="RiskMsk"
case "${1:-status}" in
  up)
    aws cloudformation create-stack --stack-name "$MSK_STACK" --template-url "$(out MskTemplateUrl)" \
      --role-arn "$(out MskCfnRoleArn)" --on-failure DELETE --tags Key=Project,Value=risk-translator >/dev/null
    echo "creating MSK (about 25-35 minutes)..."
    aws cloudformation wait stack-create-complete --stack-name "$MSK_STACK"
    echo "MSK is ready. The consumer picks it up on its next start: ./scripts/aws/start.sh" ;;
  down)
    aws cloudformation delete-stack --stack-name "$MSK_STACK"
    echo "deleting MSK..."
    aws cloudformation wait stack-delete-complete --stack-name "$MSK_STACK"
    echo "MSK deleted (no more MSK charges)" ;;
  status)
    aws cloudformation describe-stacks --stack-name "$MSK_STACK" --query 'Stacks[0].StackStatus' --output text \
      2>/dev/null || echo "no MSK right now"
    aws kafka list-clusters-v2 --cluster-name-filter risk-msk \
      --query 'ClusterInfoList[].[ClusterName,State]' --output text ;;
  *) echo "usage: $0 up|down|status"; exit 1 ;;
esac
