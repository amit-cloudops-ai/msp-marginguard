"""Authenticated Cost Explorer account-link and synchronization HTTP routes."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import UTC, datetime
from typing import Any

import boto3

from marginguard.api.errors import AuthorizationError, RequestError
from marginguard.financial.ledger import CostCorrectionService, SharedCostAllocationService
from marginguard.financial.profitability import PeriodCompleteness, ProfitabilityService
from marginguard.ingestion.repository import DynamoDbRepository
from marginguard.integrations.aws_account_connections import (
    AccountConnectionError,
    DynamoDbAccountConnectionStore,
    assume_cost_explorer_role,
    build_connection_record,
)
from marginguard.integrations.cost_explorer import (
    CostExplorerAdapter,
    CostExplorerLimitExceeded,
    CostExplorerPersistenceUnavailable,
    CostExplorerSyncConflict,
    CostExplorerSyncService,
    CostExplorerUnavailable,
    S3CostCache,
    build_cost_explorer_client,
)

LOGGER = logging.getLogger(__name__)
_ACCOUNT_RE = re.compile(r"^[0-9]{12}$")


def _response(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json; charset=utf-8",
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
        },
        "body": json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
    }


def _json_body(event: dict[str, Any], maximum: int = 16_384) -> dict[str, Any]:
    body = event.get("body")
    if not isinstance(body, str) or len(body.encode("utf-8")) > maximum:
        raise RequestError("a valid JSON request body is required")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RequestError("request body must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise RequestError("request body must be a JSON object")
    return payload


def handle_cost_route(
    event: dict[str, Any], *, tenant_id: str, actor_sub: str,
    table: Any, s3: Any, membership_resolver: Any,
) -> dict[str, Any] | None:
    """Return a response for supported Cost Explorer routes; None for other paths."""
    path = event.get("rawPath") or ""
    method = (event.get("requestContext", {}).get("http", {}).get("method")
              or event.get("httpMethod") or "").upper()
    # Central write guard. More restrictive operations retain tenant_admin-only checks below.
    if (
        method in {"POST", "PUT", "PATCH", "DELETE"}
        and membership_resolver.role_for(actor_sub, tenant_id) not in {"tenant_admin", "operator"}
    ):
        raise AuthorizationError("the active tenant role cannot perform this operation")
    store = DynamoDbAccountConnectionStore(table)
    repository = DynamoDbRepository(table)
    now = datetime.now(UTC)

    if method == "POST" and path.startswith("/v1/customers/") and "/profitability/" in path:
        customer_id = (event.get("pathParameters") or {}).get("customerId", "")
        period = (event.get("pathParameters") or {}).get("period", "")
        if not customer_id or not period:
            raise RequestError("customerId and reporting period are required")
        payload = _json_body(event, maximum=4096)
        required = {"revenue", "cloud_cost", "labour", "other_direct_cost"}
        if set(payload) != required or any(not isinstance(payload[key], bool) for key in required):
            raise RequestError("body must contain boolean revenue, cloud_cost, labour and other_direct_cost completeness flags")
        manifest = PeriodCompleteness(
            revenue=payload["revenue"], cloud_cost=payload["cloud_cost"],
            labour=payload["labour"], other_direct_cost=payload["other_direct_cost"],
        )
        try:
            result = ProfitabilityService(repository).calculate_and_record(
                tenant_id=tenant_id, customer_id=customer_id, period=period,
                completeness=manifest, actor_sub=actor_sub,
            )
        except ValueError as exc:
            raise RequestError(str(exc)) from exc
        return _response(200, {
            "tenant_id": result.tenant_id, "customer_id": result.customer_id,
            "period": result.period, "currency": result.currency,
            "contract_value": str(result.contract_value) if result.contract_value is not None else None,
            "revenue": str(result.revenue) if result.revenue is not None else None,
            "aws_direct_cost": str(result.aws_direct_cost) if result.aws_direct_cost is not None else None,
            "aws_allocated_cost": str(result.aws_allocated_cost) if result.aws_allocated_cost is not None else None,
            "cloud_cost": str(result.cloud_cost) if result.cloud_cost is not None else None,
            "labour_cost": str(result.labour_cost) if result.labour_cost is not None else None,
            "other_direct_cost": str(result.other_direct_cost) if result.other_direct_cost is not None else None,
            "direct_costs": str(result.direct_costs) if result.direct_costs is not None else None,
            "gross_profit": str(result.gross_profit) if result.gross_profit is not None else None,
            "gross_margin_pct": str(result.gross_margin_pct) if result.gross_margin_pct is not None else None,
            "cost_to_serve": str(result.cost_to_serve) if result.cost_to_serve is not None else None,
            "completeness": result.completeness.value, "missing": list(result.missing),
            "allocation_methods": list(result.allocation_methods),
            "source_record_ids": list(result.source_record_ids),
            "calc_version": result.calc_version, "input_fingerprint": result.input_fingerprint,
        })

    if method == "GET" and path == "/v1/aws/accounts":
        connections = store.list(tenant_id)
        return _response(200, {
            "accounts": [{
                "account_id": item["account_id"], "role_arn": item["role_arn"],
                "status": item["status"], "created_at": item["created_at"],
                "last_sync_status": item.get("last_sync_status", "NEVER"),
                "last_sync_at": item.get("last_sync_at"),
                "last_sync_error_code": item.get("last_sync_error_code"),
            } for item in connections],
        })

    if method == "POST" and path.startswith("/v1/costs/") and path.endswith("/allocations"):
        if membership_resolver.role_for(actor_sub, tenant_id) != "tenant_admin":
            raise AuthorizationError("tenant_admin role is required to allocate shared costs")
        cost_id = (event.get("pathParameters") or {}).get("costId", "")
        if not cost_id:
            raise RequestError("costId is required")
        payload = _json_body(event)
        if set(payload) != {"allocation_version", "allocation_method", "weights"}:
            raise RequestError("body must contain allocation_version, allocation_method and weights")
        if not isinstance(payload["weights"], dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in payload["weights"].items()):
            raise RequestError("weights must map customer IDs to decimal strings")
        try:
            result = SharedCostAllocationService(repository).allocate(
                tenant_id=tenant_id, shared_cost_id=cost_id,
                allocation_version=payload["allocation_version"],
                allocation_method=payload["allocation_method"],
                weights=payload["weights"], actor_sub=actor_sub,
            )
        except (ValueError, TypeError) as exc:
            raise RequestError(str(exc)) from exc
        return _response(201 if result["inserted"] else 200, result)

    if method == "POST" and path.startswith("/v1/costs/") and path.endswith("/corrections"):
        if membership_resolver.role_for(actor_sub, tenant_id) != "tenant_admin":
            raise AuthorizationError("tenant_admin role is required to correct financial records")
        cost_id = (event.get("pathParameters") or {}).get("costId", "")
        if not cost_id:
            raise RequestError("costId is required")
        payload = _json_body(event)
        if set(payload) != {"replacement_amount", "reason", "correction_id"}:
            raise RequestError("body must contain replacement_amount, reason and correction_id")
        try:
            result = CostCorrectionService(repository).correct(
                tenant_id=tenant_id, original_cost_id=cost_id,
                replacement_amount=payload["replacement_amount"], reason=payload["reason"],
                actor_sub=actor_sub, correction_id=payload["correction_id"],
            )
        except (ValueError, TypeError) as exc:
            raise RequestError(str(exc)) from exc
        return _response(201 if result["status"] == "applied" else 200, result)

    if method == "PUT" and path.startswith("/v1/aws/accounts/"):
        account_id = (event.get("pathParameters") or {}).get("accountId", "")
        if not _ACCOUNT_RE.fullmatch(account_id):
            raise RequestError("accountId must be a 12-digit AWS account ID")
        if membership_resolver.role_for(actor_sub, tenant_id) != "tenant_admin":
            raise AuthorizationError("tenant_admin role is required to connect an AWS account")
        payload = _json_body(event)
        if set(payload) != {"role_arn", "external_id"}:
            raise RequestError("body must contain only role_arn and external_id")
        try:
            record = build_connection_record(
                tenant_id=tenant_id, account_id=account_id,
                role_arn=payload["role_arn"], external_id=payload["external_id"],
                actor_sub=actor_sub, now=now,
            )
            # Verify role trust and account identity now. This makes no Cost Explorer
            # request and does not create or mutate resources in the linked account.
            assume_cost_explorer_role(
                record,
                sts_client=boto3.client("sts"),
                session_factory=lambda **kwargs: boto3.Session(**kwargs),
            )
            store.put(tenant_id, record)
        except AccountConnectionError as exc:
            raise RequestError(str(exc)) from exc
        LOGGER.info(json.dumps({
            "event": "aws_account_connected", "tenant_id": tenant_id,
            "actor_sub": actor_sub, "account_id": account_id,
        }))
        return _response(201, {
            "status": "connected", "account_id": account_id,
            "role_arn": record["role_arn"], "created_at": record["created_at"],
            "note": "Cost Explorer access is verified only when a sync is run.",
        })

    if method == "POST" and path == "/v1/aws/cost-sync":
        payload = _json_body(event)
        if set(payload) - {"account_id", "start", "end", "force_refresh"} or not {"account_id", "start", "end"}.issubset(payload):
            raise RequestError("body requires account_id, start and end; only force_refresh is optional")
        if not isinstance(payload.get("force_refresh", False), bool):
            raise RequestError("force_refresh must be boolean")
        account_id = payload["account_id"]
        if not isinstance(account_id, str) or not _ACCOUNT_RE.fullmatch(account_id):
            raise RequestError("account_id must be a 12-digit AWS account ID")
        try:
            from datetime import date
            span = (date.fromisoformat(payload["end"]) - date.fromisoformat(payload["start"])).days
        except (TypeError, ValueError) as exc:
            raise RequestError("start and end must be YYYY-MM-DD dates") from exc
        if span <= 0 or span > 90:
            raise RequestError("one sync request is limited to 90 days; end is exclusive")
        connection = store.get(tenant_id, account_id)
        if connection is None:
            raise RequestError("AWS account is not connected to this tenant")
        try:
            session = assume_cost_explorer_role(
                connection,
                sts_client=boto3.client("sts"),
                session_factory=lambda **kwargs: boto3.Session(**kwargs),
            )
            adapter = CostExplorerAdapter(
                build_cost_explorer_client(session), max_pages=1, max_records=300,
            )
            service = CostExplorerSyncService(
                adapter=adapter, repository=repository,
                cache=S3CostCache(s3, os.environ["UPLOAD_BUCKET_NAME"]),
            )
            result = service.sync(
                tenant_id=tenant_id, start=payload["start"], end=payload["end"],
                linked_account_ids=(account_id,),
                force_refresh=payload.get("force_refresh", False),
            )
            store.update_status(tenant_id, account_id, {
                "last_sync_status": "SUCCEEDED",
                "last_sync_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "last_sync_error_code": None,
            })
            return _response(200, {"account_id": account_id, "status": "succeeded", **result})
        except CostExplorerLimitExceeded:
            store.update_status(tenant_id, account_id, {
                "last_sync_status": "FAILED",
                "last_sync_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "last_sync_error_code": "cost_sync_limit_exceeded",
            })
            return _response(422, {
                "account_id": account_id, "status": "failed",
                "error": "requested period requires more than one Cost Explorer page; split into smaller date ranges",
            })
        except CostExplorerSyncConflict as exc:
            store.update_status(tenant_id, account_id, {
                "last_sync_status": "CORRECTION_REQUIRED",
                "last_sync_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "last_sync_error_code": "cost_correction_required",
            })
            return _response(409, {
                "account_id": account_id, "status": "correction_required",
                "cost_id": getattr(exc, "source_record_id", None),
                "previous_amount": getattr(exc, "previous_amount", None),
                "replacement_amount": getattr(exc, "new_amount", None),
                "error": "existing cost data changed; POST an audited correction for cost_id before retrying",
            })
        except Exception as exc:  # noqa: BLE001
            code = (
                "account_connection_error" if isinstance(exc, AccountConnectionError)
                else "cost_persistence_unavailable" if isinstance(exc, CostExplorerPersistenceUnavailable)
                else "cost_explorer_unavailable" if isinstance(exc, CostExplorerUnavailable)
                else "sync_failed"
            )
            try:
                store.update_status(tenant_id, account_id, {
                    "last_sync_status": "FAILED",
                    "last_sync_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "last_sync_error_code": code,
                })
            except AccountConnectionError:
                pass
            LOGGER.error(json.dumps({"event": "cost_sync_failed", "tenant_id": tenant_id,
                                     "account_id": account_id, "actor_sub": actor_sub,
                                     "error_type": type(exc).__name__}))
            return _response(503, {
                "account_id": account_id, "status": "failed", "error": code,
            })

    return None
