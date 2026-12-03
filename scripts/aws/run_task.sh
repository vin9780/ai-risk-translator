#!/usr/bin/env bash
# Run a one-off job in AWS:   ./scripts/aws/run_task.sh ingest | simulator [count]
source "$(dirname "$0")/_common.sh"
JOB="${1:?usage: $0 ingest|simulator [count]}"
case "$JOB" in
  ingest)    CMD='["python","-m","app.rag.ingest"]' ;;
  simulator) CMD="[\"python\",\"-m\",\"app.stream.producer\",\"--count\",\"${2:-20}\",\"--interval\",\"2\"]" ;;
  *) echo "unknown job $JOB"; exit 1 ;;
esac
CLUSTER=$(out ClusterName); SUBNETS=$(out PublicSubnets); SG=$(out AppSecurityGroup)
TASK=$(aws ecs run-task --cluster "$CLUSTER" --task-definition risk-jobs --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$SG],assignPublicIp=ENABLED}" \
  --overrides "{\"containerOverrides\":[{\"name\":\"jobs\",\"command\":$CMD}]}" \
  --query "tasks[0].taskArn" --output text)
echo "started $JOB: $TASK"
echo "waiting for it to finish (1-3 minutes)..."
aws ecs wait tasks-stopped --cluster "$CLUSTER" --tasks "$TASK"
CODE=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" --query "tasks[0].containers[0].exitCode" --output text)
echo "$JOB finished with exit code $CODE   (logs: aws logs tail /aws/ecs/... or the ECS console)"
[ "$CODE" = "0" ]
