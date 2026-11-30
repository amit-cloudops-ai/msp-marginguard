from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from marginguard.ingestion.repository import InMemoryRepository
from marginguard.integrations.cost_explorer import (
    COST_METRIC,
    CostExplorerAdapter,
    CostExplorerLimitExceeded,
    CostExplorerPersistenceUnavailable,
    CostExplorerSyncConflict,
    CostExplorerSyncService,
    CostExplorerUnavailable,
    InMemoryCostCache,
    S3CostCache,
    build_cost_explorer_client,
)

ACCOUNT = "123456789012"
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def page(day="2026-11-01", amount="12.3400", service="Amazon Elastic Compute Cloud - Compute",
         currency="USD", account=ACCOUNT, estimated=False, token=None):
    result = {
        "TimePeriod": {"Start": day, "End": (date.fromisoformat(day) + timedelta(days=1)).isoformat()},
        "Estimated": estimated,
        "Groups": [{
            "Keys": [account, service],
            "Metrics": {COST_METRIC: {"Amount": amount, "Unit": currency}},
        }],
    }
    response = {"ResultsByTime": [result]}
    if token:
        response["NextPageToken"] = token
    return response


class FakeCostExplorer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def get_cost_and_usage(self, **kwargs):
        self.requests.append(kwargs)
        if not self.responses:
            raise AssertionError("unexpected Cost Explorer request")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_service(client=None, repository=None, cache=None, **kwargs):
    client = client or FakeCostExplorer([page()])
    repository = repository or InMemoryRepository()
    cache = cache or InMemoryCostCache()
    adapter = CostExplorerAdapter(client, **kwargs)
    service = CostExplorerSyncService(
        adapter=adapter, repository=repository, cache=cache, clock=lambda: NOW,
    )
    return service, client, repository, cache


def test_request_is_read_only_daily_unblended_and_two_dimension_grouped():
    service, client, _, _ = make_service()
    result = service.sync(
        tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
        linked_account_ids=(ACCOUNT,),
    )
    request = client.requests[0]
    assert request["Metrics"] == ["UnblendedCost"]
    assert request["Granularity"] == "DAILY"
    assert request["TimePeriod"] == {"Start": "2026-11-01", "End": "2026-11-02"}
    assert request["GroupBy"] == [
        {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
        {"Type": "DIMENSION", "Key": "SERVICE"},
    ]
    assert request["Filter"]["Dimensions"]["Values"] == [ACCOUNT]
    assert result["inserted"] == 1


def test_end_date_is_exclusive_and_invalid_ranges_are_rejected():
    service, _, _, _ = make_service()
    with pytest.raises(ValueError, match="end is exclusive"):
        service.sync(tenant_id="tenant_a", start="2026-11-02", end="2026-11-02",
                     linked_account_ids=(ACCOUNT,))
    with pytest.raises(ValueError, match="end is exclusive"):
        service.sync(tenant_id="tenant_a", start="2026-11-03", end="2026-11-02",
                     linked_account_ids=(ACCOUNT,))
    with pytest.raises(ValueError, match="valid 12-digit"):
        service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                     linked_account_ids=("not-an-account",))


def test_fetch_follows_next_page_token_without_changing_request():
    client = FakeCostExplorer([page(token="page-2"), page(day="2026-11-02", amount="3.25")])
    service, _, repository, _ = make_service(client=client)
    result = service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-03",
                          linked_account_ids=(ACCOUNT,))
    assert len(client.requests) == 2
    assert client.requests[1]["NextPageToken"] == "page-2"
    assert "NextPageToken" not in client.requests[0]
    assert client.requests[0]["TimePeriod"] == client.requests[1]["TimePeriod"]
    assert result["inserted"] == 2
    assert len(repository._records) == 2


def test_cost_records_validate_against_canonical_schema_and_remain_unallocated():
    service, _, repository, _ = make_service()
    service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                 linked_account_ids=(ACCOUNT,))
    record = next(iter(repository._records.values()))
    schema_path = Path(__file__).parents[2] / "marginguard" / "data" / "canonical-v1.schema.json"
    schema = json.loads(schema_path.read_text())
    from jsonschema import Draft202012Validator, FormatChecker
    errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(
        record
    ))
    assert errors == []
    assert record["customer_id"] is None
    assert record["allocation_scope"] == "unallocated"
    assert record["allocation_method"] == "unallocated"
    assert record["aws_account_id"] == ACCOUNT
    assert record["amount"] == "12.3400"
    assert record["cost_category"] == "aws_compute"
    assert record["cost_basis"] == "UnblendedCost"
    assert record["source_estimated"] is False


def test_negative_costs_are_preserved_as_credits_not_discarded():
    service, _, repository, _ = make_service(
        client=FakeCostExplorer([page(amount="-2.75")])
    )
    service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                 linked_account_ids=(ACCOUNT,))
    record = next(iter(repository._records.values()))
    assert record["amount"] == "-2.75"
    assert record["cost_category"] == "credit"


@pytest.mark.parametrize(("service_name", "expected"), [
    ("Amazon Bedrock", "aws_ai_inference"),
    ("Amazon RDS", "aws_database"),
    ("Amazon S3", "aws_storage"),
    ("AWS Data Transfer", "aws_network"),
])
def test_service_category_mapping(service_name, expected):
    client = FakeCostExplorer([page(service=service_name)])
    service, _, repository, _ = make_service(client=client)
    service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                 linked_account_ids=(ACCOUNT,))
    assert next(iter(repository._records.values()))["cost_category"] == expected


def test_unsupported_currency_and_account_outside_allowlist_fail_closed():
    with pytest.raises(CostExplorerUnavailable, match="unsupported"):
        CostExplorerAdapter(FakeCostExplorer([page(currency="JPY")])).fetch(
            start="2026-11-01", end="2026-11-02", linked_account_ids=(ACCOUNT,)
        )
    with pytest.raises(CostExplorerUnavailable, match="outside the allowlist"):
        CostExplorerAdapter(FakeCostExplorer([page(account="999999999999")])).fetch(
            start="2026-11-01", end="2026-11-02", linked_account_ids=(ACCOUNT,)
        )


def test_malformed_and_non_finite_amounts_fail_closed():
    for amount in ("NaN", "Infinity", "not-money"):
        with pytest.raises(CostExplorerUnavailable):
            CostExplorerAdapter(FakeCostExplorer([page(amount=amount)])).fetch(
                start="2026-11-01", end="2026-11-02", linked_account_ids=(ACCOUNT,)
            )


def test_estimated_days_are_reported():
    service, _, _, _ = make_service(client=FakeCostExplorer([page(estimated=True)]))
    result = service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                          linked_account_ids=(ACCOUNT,))
    assert result["estimated_days"] == ["2026-11-01"]


def test_cache_prevents_repeat_cost_explorer_calls_and_force_refresh_bypasses_it():
    service, client, repository, _ = make_service(
        client=FakeCostExplorer([page(), page(amount="13.00")])
    )
    first = service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                         linked_account_ids=(ACCOUNT,))
    second = service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                          linked_account_ids=(ACCOUNT,))
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert len(client.requests) == 1
    assert second["duplicates"] == 1
    with pytest.raises(CostExplorerSyncConflict, match="existing source line changed"):
        service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                     linked_account_ids=(ACCOUNT,), force_refresh=True)
    assert len(repository._records) == 1


def test_cache_is_tenant_scoped():
    service, client, _, _ = make_service(client=FakeCostExplorer([page(), page()]))
    service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                 linked_account_ids=(ACCOUNT,))
    service.sync(tenant_id="tenant_b", start="2026-11-01", end="2026-11-02",
                 linked_account_ids=(ACCOUNT,))
    assert len(client.requests) == 2


def test_cache_expiry_is_enforced():
    cache = InMemoryCostCache()
    cache.put("key", [{"x": 1}], NOW + timedelta(seconds=1))
    assert cache.get("key", NOW) == [{"x": 1}]
    assert cache.get("key", NOW + timedelta(seconds=1)) is None


def test_page_and_record_safety_limits_are_enforced():
    adapter = CostExplorerAdapter(FakeCostExplorer([page(token="next"), page(day="2026-11-02")]), max_pages=1)
    with pytest.raises(CostExplorerLimitExceeded, match="page limit"):
        adapter.fetch(start="2026-11-01", end="2026-11-02", linked_account_ids=(ACCOUNT,))
    rows = [page(day=f"2026-11-{day:02d}")["ResultsByTime"][0] for day in (1, 2)]
    response = {"ResultsByTime": rows}
    adapter = CostExplorerAdapter(FakeCostExplorer([response]), max_records=1)
    with pytest.raises(CostExplorerLimitExceeded, match="record limit"):
        adapter.fetch(start="2026-11-01", end="2026-11-03", linked_account_ids=(ACCOUNT,))


def test_upstream_failure_returns_no_partial_result():
    client = FakeCostExplorer([RuntimeError("denied")])
    with pytest.raises(CostExplorerUnavailable, match="request failed"):
        CostExplorerAdapter(client).fetch(
            start="2026-11-01", end="2026-11-02", linked_account_ids=(ACCOUNT,)
        )


def test_retry_after_partial_batch_is_idempotent():
    from marginguard.ingestion.errors import RepositoryError

    class FailOnceRepository(InMemoryRepository):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def put_many_atomic(self, tenant_id, records):
            self.calls += 1
            if self.calls == 2:
                raise RepositoryError("transient")
            return super().put_many_atomic(tenant_id, records)

    first_day = page()["ResultsByTime"][0]
    first_day["Groups"] = [
        {"Keys": [ACCOUNT, f"Service {index:02d}"], "Metrics": {COST_METRIC: {"Amount": "1.00", "Unit": "USD"}}}
        for index in range(35)
    ]
    client = FakeCostExplorer([{"ResultsByTime": [first_day]}])
    repository = FailOnceRepository()
    service, _, _, _ = make_service(client=client, repository=repository)
    with pytest.raises(CostExplorerPersistenceUnavailable):
        service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-12-06",
                     linked_account_ids=(ACCOUNT,))
    assert len(repository._records) == 33
    # Retry re-fetches because the cache is written only after complete persistence.
    client.responses = [{"ResultsByTime": [first_day]}]
    retry = service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-12-06",
                         linked_account_ids=(ACCOUNT,))
    assert retry["inserted"] == 2
    assert retry["duplicates"] == 33
    assert len(repository._records) == 35


def test_tenant_context_and_timezone_aware_clock_are_required():
    service, _, _, _ = make_service()
    with pytest.raises(ValueError, match="tenant_id"):
        service.sync(tenant_id="", start="2026-11-01", end="2026-11-02",
                     linked_account_ids=(ACCOUNT,))
    service._clock = lambda: datetime(2026, 11, 30)
    with pytest.raises(ValueError, match="offset-aware"):
        service.sync(tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
                     linked_account_ids=(ACCOUNT,))


def test_sdk_client_factory_pins_cost_explorer_endpoint_and_retries():
    class FakeSession:
        def __init__(self):
            self.request = None

        def client(self, service_name, **kwargs):
            self.request = (service_name, kwargs)
            return "client"

    session = FakeSession()
    assert build_cost_explorer_client(session) == "client"
    service_name, kwargs = session.request
    assert service_name == "ce"
    assert kwargs["region_name"] == "us-east-1"
    assert kwargs["config"].retries["mode"] == "standard"
    assert kwargs["config"].retries["max_attempts"] == 2


def test_s3_cache_is_tenant_prefixed_encrypted_and_expires():
    import io

    class FakeS3:
        def __init__(self):
            self.objects = {}
            self.last_put = None

        def put_object(self, **kwargs):
            self.last_put = kwargs
            self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

        def get_object(self, Bucket, Key):
            return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    client = FakeS3()
    cache = S3CostCache(client, "margin-cache-bucket")
    key = "a" * 64
    expires = NOW + timedelta(hours=1)
    rows = [{"day": "2026-11-01", "amount": "1.00"}]
    cache.put(key, rows, expires, tenant_id="tenant_a")
    assert client.last_put["ServerSideEncryption"] == "AES256"
    assert client.last_put["Key"].startswith("tenants/tenant_a/cost-explorer-cache/")
    assert cache.get(key, NOW, tenant_id="tenant_a") == rows
    assert cache.get(key, expires, tenant_id="tenant_a") is None
    with pytest.raises(ValueError, match="tenant_id"):
        cache.get(key, NOW)


def test_s3_cache_does_not_cross_tenant_prefixes():
    class NotFound(Exception):
        def __init__(self):
            self.response = {"Error": {"Code": "NoSuchKey"}}

    class FakeS3:
        def __init__(self):
            self.keys = []

        def get_object(self, Bucket, Key):
            self.keys.append(Key)
            raise NotFound()

    client = FakeS3()
    cache = S3CostCache(client, "margin-cache-bucket")
    cache.get("b" * 64, NOW, tenant_id="tenant_one")
    cache.get("b" * 64, NOW, tenant_id="tenant_two")
    assert client.keys[0] != client.keys[1]
    assert client.keys[0].startswith("tenants/tenant_one/")
    assert client.keys[1].startswith("tenants/tenant_two/")


def test_audited_cost_correction_allows_future_sync_and_detects_next_revision():
    from marginguard.financial.ledger import CostCorrectionService

    client = FakeCostExplorer([page(amount="100.00"), page(amount="80.000"), page(amount="90.00"), page(amount="90.00")])
    service, _, repository, _ = make_service(client=client)
    service.sync(
        tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
        linked_account_ids=(ACCOUNT,),
    )
    original_id = next(iter(repository._records.values()))["id"]
    correction = CostCorrectionService(repository, lambda: NOW).correct(
        tenant_id="tenant_a", original_cost_id=original_id,
        replacement_amount="80", reason="AWS revised usage", actor_sub="admin",
        correction_id="correction-1",
    )
    assert correction["status"] == "applied"
    refreshed = service.sync(
        tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
        linked_account_ids=(ACCOUNT,), force_refresh=True,
    )
    assert refreshed["corrected"] == 1
    assert refreshed["inserted"] == 0
    with pytest.raises(CostExplorerSyncConflict, match="changed again") as conflict:
        service.sync(
            tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
            linked_account_ids=(ACCOUNT,), force_refresh=True,
        )
    assert conflict.value.source_record_id == original_id
    assert conflict.value.previous_amount == "80"
    assert conflict.value.new_amount == "90.00"
    CostCorrectionService(repository, lambda: NOW).correct(
        tenant_id="tenant_a", original_cost_id=original_id,
        replacement_amount="90", reason="Second AWS revision", actor_sub="admin",
        correction_id="correction-2",
    )
    refreshed_again = service.sync(
        tenant_id="tenant_a", start="2026-11-01", end="2026-11-02",
        linked_account_ids=(ACCOUNT,), force_refresh=True,
    )
    assert refreshed_again["corrected"] == 1
    costs = repository.list("tenant_a", "cost")
    assert sum((__import__("decimal").Decimal(row["amount"]) for row in costs), __import__("decimal").Decimal(0)) == __import__("decimal").Decimal("90")
