"""Read-only AWS Cost Explorer ingestion into canonical tenant cost records.

This module never creates or modifies AWS resources. The caller supplies an
already-authorized Cost Explorer client and tenant-scoped repository.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

import boto3
from botocore.config import Config

from marginguard.ingestion.errors import IdempotencyConflict, RepositoryError

SOURCE_SYSTEM = "aws_cost_explorer"
COST_METRIC = "UnblendedCost"
MAX_RANGE_DAYS = 400
MAX_PAGES = 100
MAX_RECORDS = 10_000
WRITE_BATCH_SIZE = 33
COST_EXPLORER_API_REGION = "us-east-1"


def build_cost_explorer_client(session: Any | None = None) -> Any:
    """Build a read-only Cost Explorer SDK client; no request is made here."""
    sdk_session = session or boto3.session.Session()
    return sdk_session.client(
        "ce",
        region_name=COST_EXPLORER_API_REGION,
        config=Config(
            retries={"mode": "standard", "max_attempts": 2},
            connect_timeout=2,
            read_timeout=8,
        ),
    )


_ACCOUNT_RE = re.compile(r"^[0-9]{12}$")


class CostExplorerError(Exception):
    """Base error for Cost Explorer synchronization."""


class CostExplorerUnavailable(CostExplorerError):
    """The upstream Cost Explorer API failed or returned malformed data."""


class CostExplorerLimitExceeded(CostExplorerError):
    """A configured request/page/record safety ceiling was reached."""


class CostExplorerSyncConflict(CostExplorerError):
    """Previously imported source data changed and needs an explicit correction."""

    def __init__(self, message: str, *, source_record_id: str | None = None,
                 previous_amount: str | None = None, new_amount: str | None = None) -> None:
        super().__init__(message)
        self.source_record_id = source_record_id
        self.previous_amount = previous_amount
        self.new_amount = new_amount


class CostExplorerPersistenceUnavailable(CostExplorerError):
    """Canonical cost persistence failed; retry unchanged input safely."""


class CostCache(Protocol):
    def get(self, key: str, now: datetime, *, tenant_id: str | None = None) -> list[dict[str, Any]] | None: ...
    def put(self, key: str, value: list[dict[str, Any]], expires_at: datetime, *, tenant_id: str | None = None) -> None: ...


class InMemoryCostCache:
    """Small deterministic cache for tests and single-process development only."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[datetime, list[dict[str, Any]]]] = {}

    def get(self, key: str, now: datetime, *, tenant_id: str | None = None) -> list[dict[str, Any]] | None:
        item = self._items.get(key)
        if item is None:
            return None
        expires_at, value = item
        if now >= expires_at:
            self._items.pop(key, None)
            return None
        return [dict(row) for row in value]

    def put(self, key: str, value: list[dict[str, Any]], expires_at: datetime, *, tenant_id: str | None = None) -> None:
        self._items[key] = (expires_at, [dict(row) for row in value])


def _iso_day(value: date | str, field: str) -> str:
    if isinstance(value, datetime):
        raise TypeError(f"{field} must be a date, not datetime")
    try:
        parsed = value if isinstance(value, date) else date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must use YYYY-MM-DD") from exc
    return parsed.isoformat()


def _category(service: str, amount: Decimal) -> str:
    if amount < 0:
        return "credit"
    value = service.casefold()
    if any(term in value for term in ("bedrock", "sagemaker", "artificial intelligence")):
        return "aws_ai_inference"
    if any(term in value for term in ("database", "rds", "dynamodb", "redshift", "elasticache")):
        return "aws_database"
    if any(term in value for term in ("s3", "ebs", "storage", "backup")):
        return "aws_storage"
    if any(term in value for term in ("data transfer", "cloudfront", "nat gateway", "network")):
        return "aws_network"
    if any(term in value for term in ("ec2", "elastic compute", "lambda", "ecs", "eks", "fargate", "lightsail")):
        return "aws_compute"
    return "other_direct"


def _decimal_amount(value: Any) -> Decimal:
    if not isinstance(value, str):
        raise CostExplorerUnavailable("Cost Explorer amount must be a decimal string")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise CostExplorerUnavailable("Cost Explorer returned an invalid amount") from exc
    if not amount.is_finite():
        raise CostExplorerUnavailable("Cost Explorer returned a non-finite amount")
    return amount


def _stable_id(value: str, prefix: str = "ce") -> str:
    return f"{prefix}_{hashlib.sha256(value.encode('utf-8')).hexdigest()[:40]}"


class S3CostCache:
    """Tenant-prefixed persistent cache using the existing private S3 data bucket."""

    def __init__(self, client: Any, bucket: str, prefix: str = "cost-explorer-cache") -> None:
        if not bucket or not re.fullmatch(r"[A-Za-z0-9.-]{3,63}", bucket):
            raise ValueError("a valid S3 bucket name is required")
        self._client = client
        self._bucket = bucket
        self._prefix = prefix.strip("/")

    def _key(self, tenant_id: str, key: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", tenant_id):
            raise ValueError("invalid tenant identifier")
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError("invalid cache key")
        return f"tenants/{tenant_id}/{self._prefix}/{key}.json"

    def get(self, key: str, now: datetime, *, tenant_id: str | None = None) -> list[dict[str, Any]] | None:
        if tenant_id is None:
            raise ValueError("tenant_id is required for persistent cache access")
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=self._key(tenant_id, key))
            payload = json.loads(response["Body"].read().decode("utf-8"))
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code in {"NoSuchKey", "NotFound", "404"}:
                return None
            raise CostExplorerUnavailable("persistent Cost Explorer cache read failed") from exc
        if payload.get("version") != 1 or not isinstance(payload.get("rows"), list):
            raise CostExplorerUnavailable("persistent Cost Explorer cache entry is malformed")
        expires_at = datetime.fromisoformat(payload["expires_at"])
        if expires_at.tzinfo is None:
            raise CostExplorerUnavailable("persistent Cost Explorer cache expiry is invalid")
        if now >= expires_at:
            return None
        return payload["rows"]

    def put(self, key: str, value: list[dict[str, Any]], expires_at: datetime, *, tenant_id: str | None = None) -> None:
        if tenant_id is None:
            raise ValueError("tenant_id is required for persistent cache access")
        payload = json.dumps({
            "version": 1,
            "expires_at": expires_at.astimezone(UTC).isoformat(),
            "rows": value,
        }, separators=(",", ":"), sort_keys=True).encode("utf-8")
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=self._key(tenant_id, key),
                Body=payload,
                ContentType="application/json",
                ServerSideEncryption="AES256",
            )
        except Exception as exc:
            raise CostExplorerUnavailable("persistent Cost Explorer cache write failed") from exc


class CostExplorerAdapter:
    """Paginated, account-scoped Cost Explorer reader; no customer allocation."""

    def __init__(
        self,
        client: Any,
        *,
        supported_currencies: frozenset[str] = frozenset({"INR", "USD", "EUR", "GBP"}),
        max_pages: int = MAX_PAGES,
        max_records: int = MAX_RECORDS,
    ) -> None:
        self._client = client
        self._currencies = supported_currencies
        self._max_pages = max_pages
        self._max_records = max_records

    def fetch(
        self,
        *,
        start: date | str,
        end: date | str,
        linked_account_ids: tuple[str, ...],
    ) -> list[dict[str, Any]]:
        start_day, end_day = _iso_day(start, "start"), _iso_day(end, "end")
        start_date, end_date = date.fromisoformat(start_day), date.fromisoformat(end_day)
        span = (end_date - start_date).days
        if span <= 0 or span > MAX_RANGE_DAYS:
            raise ValueError(f"date range must be 1 to {MAX_RANGE_DAYS} days; end is exclusive")
        accounts = tuple(sorted(set(linked_account_ids)))
        if not accounts or any(not _ACCOUNT_RE.fullmatch(account) for account in accounts):
            raise ValueError("one or more valid 12-digit linked AWS account IDs are required")

        base_request: dict[str, Any] = {
            "TimePeriod": {"Start": start_day, "End": end_day},
            "Granularity": "DAILY",
            "Metrics": [COST_METRIC],
            "GroupBy": [
                {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
                {"Type": "DIMENSION", "Key": "SERVICE"},
            ],
            "Filter": {"Dimensions": {"Key": "LINKED_ACCOUNT", "Values": list(accounts)}},
        }
        rows: list[dict[str, Any]] = []
        token: str | None = None
        pages = 0
        try:
            while True:
                if pages >= self._max_pages:
                    raise CostExplorerLimitExceeded("Cost Explorer pagination exceeded configured page limit")
                request = dict(base_request)
                if token:
                    request["NextPageToken"] = token
                response = self._client.get_cost_and_usage(**request)
                pages += 1
                results = response.get("ResultsByTime")
                if not isinstance(results, list):
                    raise CostExplorerUnavailable("Cost Explorer response is missing ResultsByTime")
                for period in results:
                    interval = period.get("TimePeriod") or {}
                    day = _iso_day(interval.get("Start", ""), "result start")
                    if not (start_day <= day < end_day):
                        raise CostExplorerUnavailable("Cost Explorer returned a date outside the requested range")
                    for group in period.get("Groups") or []:
                        keys = group.get("Keys") or []
                        if len(keys) != 2 or not keys[0] or not keys[1]:
                            raise CostExplorerUnavailable("Cost Explorer returned an invalid account/service group")
                        account_id, service = keys
                        if account_id not in accounts:
                            raise CostExplorerUnavailable("Cost Explorer returned an account outside the allowlist")
                        metric = (group.get("Metrics") or {}).get(COST_METRIC) or {}
                        amount = _decimal_amount(metric.get("Amount"))
                        currency = metric.get("Unit")
                        if currency not in self._currencies:
                            raise CostExplorerUnavailable(f"unsupported Cost Explorer currency: {currency!r}")
                        identity = f"{day}|{account_id}|{service}|{currency}|{COST_METRIC}"
                        if not isinstance(period.get("Estimated", False), bool):
                            raise CostExplorerUnavailable("Cost Explorer Estimated flag must be boolean")
                        rows.append({
                            "day": day,
                            "account_id": account_id,
                            "service": service,
                            "amount": format(amount, "f"),
                            "currency": currency,
                            "estimated": bool(period.get("Estimated", False)),
                            "source_record_id": _stable_id(identity),
                        })
                        if len(rows) > self._max_records:
                            raise CostExplorerLimitExceeded("Cost Explorer result exceeded configured record limit")
                token = response.get("NextPageToken")
                if not token:
                    break
        except CostExplorerError:
            raise
        except Exception as exc:
            raise CostExplorerUnavailable("Cost Explorer request failed; no partial result was returned") from exc
        return rows


class CostExplorerSyncService:
    """Fetch, cache and persist tenant-scoped, explicitly unallocated AWS cost lines."""

    def __init__(
        self,
        *,
        adapter: CostExplorerAdapter,
        repository: Any,
        cache: CostCache,
        clock: Callable[[], datetime] | None = None,
        cache_ttl: timedelta = timedelta(hours=6),
    ) -> None:
        if cache_ttl <= timedelta(0):
            raise ValueError("cache_ttl must be positive")
        self._adapter = adapter
        self._repository = repository
        self._cache = cache
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cache_ttl = cache_ttl

    @staticmethod
    def _cache_key(tenant_id: str, start: str, end: str, accounts: tuple[str, ...]) -> str:
        raw = json.dumps([tenant_id, start, end, list(accounts), COST_METRIC], separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def sync(
        self,
        *,
        tenant_id: str,
        start: date | str,
        end: date | str,
        linked_account_ids: tuple[str, ...],
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        if not tenant_id or len(tenant_id) > 128:
            raise ValueError("tenant_id must come from authenticated server context")
        start_day, end_day = _iso_day(start, "start"), _iso_day(end, "end")
        accounts = tuple(sorted(set(linked_account_ids)))
        now = self._clock()
        if now.tzinfo is None:
            raise ValueError("clock must return an offset-aware datetime")
        now_utc = now.astimezone(UTC)
        cache_key = self._cache_key(tenant_id, start_day, end_day, accounts)
        rows = None if force_refresh else self._cache.get(cache_key, now_utc, tenant_id=tenant_id)
        cache_hit = rows is not None
        if rows is None:
            rows = self._adapter.fetch(start=start_day, end=end_day, linked_account_ids=accounts)

        correction_records = [
            item for item in self._repository.list(tenant_id, "evidence")
            if item.get("source_system") == "margin_guard_cost_correction"
        ]
        correction_evidence: dict[str, str] = {}
        for item in sorted(correction_records, key=lambda row: (row.get("created_at", ""), row.get("source_record_id", ""))):
            fields = item.get("extracted_fields", {})
            original_id = fields.get("original_cost_id")
            new_amount = fields.get("new_amount")
            if original_id and new_amount is not None:
                correction_evidence[original_id] = new_amount
        records: list[dict[str, Any]] = []
        corrected = 0
        existing_duplicates = 0
        for row in rows:
            corrected_amount = correction_evidence.get(row["source_record_id"])
            if corrected_amount is not None:
                if Decimal(corrected_amount) != Decimal(row["amount"]):
                    raise CostExplorerSyncConflict(
                        "Cost Explorer source changed again after its last audited correction",
                        source_record_id=row["source_record_id"],
                        previous_amount=corrected_amount, new_amount=row["amount"],
                    )
                corrected += 1
                continue
            amount = _decimal_amount(row["amount"])
            record_id = row["source_record_id"]
            existing = self._repository.get(tenant_id, "cost", record_id)
            if existing is not None:
                previous = _decimal_amount(existing["amount"])
                if previous != amount:
                    raise CostExplorerSyncConflict(
                        "existing source line changed in Cost Explorer; apply an audited correction",
                        source_record_id=record_id,
                        previous_amount=format(previous, "f"), new_amount=format(amount, "f"),
                    )
                existing_duplicates += 1
                continue
            day = date.fromisoformat(row["day"])
            timestamp = datetime.combine(day, datetime.min.time(), UTC).isoformat().replace("+00:00", "Z")
            records.append({
                "schema_version": "1.0",
                "tenant_id": tenant_id,
                "id": record_id,
                "created_at": now_utc.isoformat().replace("+00:00", "Z"),
                "updated_at": now_utc.isoformat().replace("+00:00", "Z"),
                "source": {
                    "system": SOURCE_SYSTEM,
                    "record_id": record_id,
                    "retrieved_at": now_utc.isoformat().replace("+00:00", "Z"),
                },
                "customer_id": None,
                "period": day.strftime("%Y-%m"),
                "occurred_at": timestamp,
                "cost_category": _category(row["service"], amount),
                "amount": format(amount, "f"),
                "currency": row["currency"],
                "allocation_scope": "unallocated",
                "allocation_method": "unallocated",
                "aws_account_id": row["account_id"],
                "aws_service": row["service"],
                "cost_basis": COST_METRIC,
                "source_estimated": row["estimated"],
                "description": f"AWS Cost Explorer {COST_METRIC}: {row['service']} ({'estimated' if row['estimated'] else 'reported'})",
                "_entity_type": "cost",
            })

        inserted = duplicates = 0
        try:
            for offset in range(0, len(records), WRITE_BATCH_SIZE):
                result = self._repository.put_many_atomic(tenant_id, records[offset:offset + WRITE_BATCH_SIZE])
                inserted += result["inserted"]
                duplicates += result["duplicates"]
        except IdempotencyConflict as exc:
            raise CostExplorerSyncConflict("existing source line changed; an audited correction is required") from exc
        except RepositoryError as exc:
            raise CostExplorerPersistenceUnavailable(
                "cost persistence failed; no financial overwrite was attempted and retry is safe"
            ) from exc
        except Exception as exc:
            raise CostExplorerPersistenceUnavailable(
                "cost persistence failed; retry is safe for unchanged source lines"
            ) from exc

        if not cache_hit:
            self._cache.put(cache_key, rows, now_utc + self._cache_ttl, tenant_id=tenant_id)
        return {
            "tenant_id": tenant_id,
            "start": start_day,
            "end_exclusive": end_day,
            "metric": COST_METRIC,
            "granularity": "DAILY",
            "cache_hit": cache_hit,
            "rows_received": len(rows),
            "inserted": inserted,
            "duplicates": duplicates + existing_duplicates,
            "corrected": corrected,
            "unallocated": len(rows),
            "currencies": sorted({row["currency"] for row in rows}),
            "estimated_days": sorted({row["day"] for row in rows if row["estimated"]}),
        }
