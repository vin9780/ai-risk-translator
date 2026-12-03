#!/usr/bin/env bash
# Invite someone to the deployed app:   ./scripts/aws/invite_user.sh friend@example.com
# Cognito emails them a temporary password; they choose their own at first sign-in.
source "$(dirname "$0")/_common.sh"
EMAIL="${1:?usage: $0 email}"
aws cognito-idp admin-create-user --user-pool-id "$(out UserPoolId)" --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL >/dev/null
echo "invited $EMAIL - they sign in at $(out AppUrl)"
