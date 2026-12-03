#!/usr/bin/env bash
# Store (or replace) the Anthropic API key in AWS Secrets Manager. The key is typed hidden, so it never lands
# in your shell history, in the repo, or in chat.
source "$(dirname "$0")/_common.sh"
NAME="risk-translator/anthropic-api-key"
read -r -s -p "Paste your Anthropic API key (input hidden): " KEY; echo
[[ "$KEY" == sk-ant-* ]] || { echo "That doesn't look like an Anthropic key (sk-ant-...)."; exit 1; }
if aws secretsmanager describe-secret --secret-id "$NAME" >/dev/null 2>&1; then
  aws secretsmanager put-secret-value --secret-id "$NAME" --secret-string "$KEY" >/dev/null && echo "updated $NAME"
else
  aws secretsmanager create-secret --name "$NAME" --description "Anthropic key for the AI Risk Translator" \
    --secret-string "$KEY" >/dev/null && echo "created $NAME"
fi
