from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
INFRA = ROOT / "infra"
WORKFLOWS = ROOT / ".github" / "workflows"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_frontend_origin_is_private_and_cloudfront_only():
    template = read(INFRA / "template-frontend.yaml")
    assert "BlockPublicAcls: true" in template
    assert "BlockPublicPolicy: true" in template
    assert "IgnorePublicAcls: true" in template
    assert "RestrictPublicBuckets: true" in template
    assert "OriginAccessControlId:" in template
    assert "SigningBehavior: always" in template
    assert "AWS:SourceArn:" in template
    assert "WebsiteConfiguration:" not in template
    assert "ViewerProtocolPolicy: redirect-to-https" in template
    assert "CloudFrontDefaultCertificate: true" in template
    assert "Header: Permissions-Policy" in template


def test_frontend_cache_policy_separates_html_from_fingerprinted_assets():
    template = read(INFRA / "template-frontend.yaml")
    assert "DefaultTTL: 60" in template
    assert "DefaultTTL: 31536000" in template
    assert "PathPattern: /_astro/*" in template
    assert "MinTTL: 0" in template


def test_api_stack_exposes_environment_and_capacity_guardrails():
    template = read(INFRA / "template-api.yaml")
    assert "EnvironmentName:" in template
    assert "APP_ENV: !Ref EnvironmentName" in template
    assert "ApiThrottleRateLimit:" in template
    assert "ApiThrottleBurstLimit:" in template
    assert "LambdaReservedConcurrency:" in template
    assert "ReservedConcurrentExecutions: !Ref LambdaReservedConcurrency" in template
    assert "ThrottlingRateLimit: !Ref ApiThrottleRateLimit" in template
    assert "ThrottlingBurstLimit: !Ref ApiThrottleBurstLimit" in template
    assert "AWS::CloudWatch::Dashboard" in template
    assert "AWS::CloudWatch::Alarm" in template


def test_budget_requires_owner_supplied_limit_and_alert_subscriber():
    template = read(INFRA / "template-budget.yaml")
    limit_block = template.split("  MonthlyLimitUsd:\n", 1)[1].split("\n  AlertEmail:", 1)[0]
    assert "Default:" not in limit_block
    assert "NotificationType: ACTUAL" in template
    assert "NotificationType: FORECASTED" in template
    assert "Address: !Ref AlertEmail" in template


def test_api_deployment_prepares_but_does_not_execute_change_set():
    workflow = read(WORKFLOWS / "deploy-prepare.yml")
    assert "workflow_dispatch:" in workflow
    assert "id-token: write" in workflow
    assert "--no-execute-changeset" in workflow
    assert "execute-change-set" not in workflow
    assert "aws-${{ inputs.environment }}" in workflow
    assert "AWS_ACCESS_KEY_ID" not in workflow


def test_change_set_execution_is_separate_and_requires_typed_confirmation():
    workflow = read(WORKFLOWS / "deploy-execute.yml")
    assert "workflow_dispatch:" in workflow
    assert "confirmation:" in workflow
    assert '[[ "$CONFIRMATION" == "EXECUTE" ]]' in workflow
    assert "aws cloudformation execute-change-set" in workflow
    assert "id-token: write" in workflow
    assert "aws-${{ inputs.environment }}" in workflow


def test_frontend_and_supporting_stack_deployments_are_manual():
    frontend = read(WORKFLOWS / "deploy-frontend.yml")
    supporting = read(WORKFLOWS / "deploy-auxiliary-prepare.yml")
    assert "workflow_dispatch:" in frontend
    assert '[[ "$CONFIRMATION" == "DEPLOY_FRONTEND" ]]' in frontend
    assert "aws s3 sync" in frontend
    assert "aws cloudfront create-invalidation" in frontend
    assert "workflow_dispatch:" in supporting
    assert "create-change-set" in supporting
    assert "execute-change-set" not in supporting


def test_dependency_locks_are_committed_and_used_by_ci():
    artifacts = read(INFRA / "template-artifacts.yaml")
    assert "BlockPublicAcls: true" in artifacts
    assert "RestrictPublicBuckets: true" in artifacts
    assert "VersioningConfiguration:" in artifacts
    assert "ExpirationInDays: 90" in artifacts
    assert (ROOT / "infra" / "template-artifacts.yaml").is_file()
    assert (ROOT / "uv.lock").is_file()
    assert (ROOT / "backend" / "requirements.txt").is_file()
    assert (ROOT / "frontend" / "package-lock.json").is_file()
    ci = read(WORKFLOWS / "ci.yml")
    frontend = read(WORKFLOWS / "frontend-ci.yml")
    assert "uv lock --check" in ci
    assert "sam build" in ci
    assert "--use-container" in ci
    assert "npm ci" in frontend
