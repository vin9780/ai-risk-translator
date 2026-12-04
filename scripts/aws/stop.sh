#!/usr/bin/env bash
# Stop paying for compute: scale every service to 0 and stop the database.
# Left running while stopped: load balancer (~$0.55/day), CloudFront, S3, Cognito (pennies).
# MSK can't be stopped, only deleted: the scheduler does that at 18:00, or ./scripts/aws/msk.sh down.
# RDS starts itself again after 7 days if left stopped - run this again then, or `cdk destroy` for long breaks.
source "$(dirname "$0")/_common.sh"
CLUSTER=$(out ClusterName)
SERVICES="risk-api risk-consumer risk-mcp"
for s in $SERVICES; do
  aws ecs update-service --cluster "$CLUSTER" --service "$s" --desired-count 0 >/dev/null && echo "stopped $s"
done
aws rds stop-db-instance --db-instance-identifier "$(out DbInstanceId)" >/dev/null 2>&1 \
  && echo "stopping database" || echo "database already stopped"
