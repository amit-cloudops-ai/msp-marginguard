from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = (ROOT / "infra" / "template-api.yaml").read_text(encoding="utf-8")


def statement(sid: str) -> str:
    match = re.search(
        rf"(?ms)^\s+- Sid: {re.escape(sid)}\n(.*?)(?=^\s+- Sid:|^\s+Events:)",
        TEMPLATE,
    )
    assert match is not None, f"missing IAM statement: {sid}"
    return match.group(1)


def test_lambda_cannot_use_broad_dynamodb_update_item_permission():
    tenant_data = statement("TenantDataAccess")
    assert "dynamodb:UpdateItem" not in tenant_data


def test_dynamodb_update_item_is_limited_to_rate_limit_counters():
    rate_limit = statement("TenantRateLimitCountersOnly")
    assert "dynamodb:UpdateItem" in rate_limit
    assert "dynamodb:Attributes: [PK, SK, expires_at, request_count]" in rate_limit
    assert 'dynamodb:LeadingKeys: ["TENANT#*"]' in rate_limit
    assert "dynamodb:ReturnValues: NONE" in rate_limit
    assert 'dynamodb:LeadingKeys: "false"' in rate_limit
