#!/usr/bin/env bash
# One-time: create the Cognito user pool for local login testing, and invite you.
#   ./scripts/cognito_setup.sh you@example.com
# Prints the lines to paste into .env (backend) and frontend/.env.local. Nothing printed here is secret.
# In Step 10, CDK creates the same pool for the cloud (with the CloudFront URL added as a callback).
set -euo pipefail
EMAIL="${1:?usage: $0 your-email}"
REGION="${AWS_REGION:-us-east-1}"
APP_URL="http://localhost:5173/"      # npm run dev
DOCKER_URL="http://localhost:3000/"   # the web container

POOL=$(aws cognito-idp create-user-pool --region "$REGION" --pool-name risk-translator-users \
  --admin-create-user-config AllowAdminCreateUserOnly=true \
  --username-attributes email --auto-verified-attributes email \
  --policies 'PasswordPolicy={MinimumLength=12,RequireUppercase=true,RequireLowercase=true,RequireNumbers=true,RequireSymbols=false}' \
  --query UserPool.Id --output text)
echo "user pool: $POOL"

PREFIX="risk-translator-$(openssl rand -hex 3)"
aws cognito-idp create-user-pool-domain --region "$REGION" --user-pool-id "$POOL" --domain "$PREFIX" >/dev/null
echo "login domain: $PREFIX"

CLIENT=$(aws cognito-idp create-user-pool-client --region "$REGION" --user-pool-id "$POOL" --client-name web \
  --no-generate-secret \
  --allowed-o-auth-flows code --allowed-o-auth-flows-user-pool-client \
  --allowed-o-auth-scopes openid email profile \
  --supported-identity-providers COGNITO \
  --callback-urls "$APP_URL" "$DOCKER_URL" --logout-urls "$APP_URL" "$DOCKER_URL" \
  --explicit-auth-flows ALLOW_USER_SRP_AUTH ALLOW_REFRESH_TOKEN_AUTH \
  --access-token-validity 60 --id-token-validity 60 --refresh-token-validity 1 \
  --token-validity-units AccessToken=minutes,IdToken=minutes,RefreshToken=days \
  --prevent-user-existence-errors ENABLED \
  --query UserPoolClient.ClientId --output text)
echo "app client: $CLIENT"

# Cognito emails you a temporary password; you choose your own on first sign-in.
aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL >/dev/null
echo "invited: $EMAIL (check your inbox for the temporary password)"

cat <<OUT

# ---- add to .env (backend) ----
AUTH_ENABLED=true
COGNITO_REGION=$REGION
COGNITO_USER_POOL_ID=$POOL
COGNITO_CLIENT_ID=$CLIENT

# ---- put in frontend/.env.local ----
VITE_AUTH_ENABLED=true
VITE_COGNITO_AUTHORITY=https://cognito-idp.$REGION.amazonaws.com/$POOL
VITE_COGNITO_CLIENT_ID=$CLIENT
VITE_COGNITO_DOMAIN=https://$PREFIX.auth.$REGION.amazoncognito.com

# ---- to delete it all later ----
# aws cognito-idp delete-user-pool-domain --region $REGION --user-pool-id $POOL --domain $PREFIX
# aws cognito-idp delete-user-pool --region $REGION --user-pool-id $POOL
OUT
