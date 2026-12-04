#!/usr/bin/env bash
# Start everything again (about 5 minutes):   ./scripts/aws/start.sh
source "$(dirname "$0")/_common.sh"
CLUSTER=$(out ClusterName); DB=$(out DbInstanceId)
aws rds start-db-instance --db-instance-identifier "$DB" >/dev/null 2>&1 && echo "starting database" || true
echo "waiting for the database..."
aws rds wait db-instance-available --db-instance-identifier "$DB"
SERVICES="risk-api risk-consumer"
echo "MSK: $(aws kafka list-clusters-v2 --cluster-name-filter risk-msk --query 'ClusterInfoList[0].State' --output text)  (none? ./scripts/aws/msk.sh up)"
for s in $SERVICES; do
  aws ecs update-service --cluster "$CLUSTER" --service "$s" --desired-count 1 >/dev/null && echo "started $s"
done
echo "waiting for the services to become healthy..."
aws ecs wait services-stable --cluster "$CLUSTER" --services $SERVICES
echo "ready: $(out AppUrl)"
