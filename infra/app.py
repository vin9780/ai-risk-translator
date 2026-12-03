#!/usr/bin/env python3
"""CDK entry point.   cd infra && cdk deploy
Account and region come from your AWS CLI login (aws configure / aws login); region defaults to us-east-1."""
import os

import aws_cdk as cdk

from stacks.risk_stack import RiskTranslatorStack

app = cdk.App()
RiskTranslatorStack(
    app, "RiskTranslator",
    env=cdk.Environment(account=os.getenv("CDK_DEFAULT_ACCOUNT"),
                        region=os.getenv("CDK_DEFAULT_REGION", "us-east-1")),
    description="AI Risk Translator: React + FastAPI + Claude on ECS Fargate, RDS, CloudFront, Cognito",
)
cdk.Tags.of(app).add("project", "ai-risk-translator")     # every resource tagged, so costs can be filtered
app.synth()
