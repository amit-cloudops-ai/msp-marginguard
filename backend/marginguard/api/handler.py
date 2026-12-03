"""AWS HTTP API v2 Lambda handler for authenticated CSV ingestion.

API Gateway's JWT authorizer verifies token signature, issuer, expiry and app-client
identity. This handler additionally enforces Cognito access-token use and resolves
the tenant exclusively through a server-side membership record.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

import boto3

from marginguard.api.cost_routes import handle_cost_route
from marginguard.api.errors import (
    ApiError,
    AuthenticationError,
    AuthorizationError,
    RequestError,
    UnsupportedMediaType,
)
from marginguard.api.intelligence_routes import handle_intelligence_route
from marginguard.api.security import DynamoDbMembershipResolver, DynamoDbRateLimiter
from marginguard.ingestion import CsvImportSpec, CsvIngestor, DynamoDbRepository
from marginguard.ingestion.archive import S3RawUploadArchive
from marginguard.ingestion.errors import CsvFormatError, IdempotencyConflict, RepositoryError
from marginguard.integrations.aws_account_connections import AccountConnectionError
from marginguard.integrations.cost_explorer import CostExplorerPersistenceUnavailable, CostExplorerUnavailable

LOGGER = logging.getLogger()
LOGGER.setLevel(os.getenv("LOG_LEVEL", "INFO"))
_CACHED_DEPENDENCIES: tuple[Any, Any, Any, Any, Any] | None = None
_CACHED_SCHEMA: dict[str, Any] | None = None
MAX_BODY_BYTES = 1_000_000
PROFILE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


def _json_response(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"},
        "body": json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
    }


def _header(event: dict[str, Any], name: str) -> str | None:
    headers = event.get("headers") or {}
    return next((str(v) for k, v in headers.items() if k.lower() == name.lower()), None)


def _claims(event: dict[str, Any]) -> dict[str, Any]:
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    claims = ((authorizer.get("jwt") or {}).get("claims") or {})
    if not claims.get("sub") or claims.get("token_use") != "access":
        raise AuthenticationError("a valid Cognito access token is required")
    allowed_clients = set(filter(None, os.getenv("COGNITO_CLIENT_IDS", "").split(",")))
    if not allowed_clients or claims.get("client_id") not in allowed_clients:
        raise AuthenticationError("token was issued to an unapproved application client")
    return claims


def _body_bytes(event: dict[str, Any]) -> bytes:
    body = event.get("body")
    if not isinstance(body, str):
        raise RequestError("CSV request body is required")
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RequestError("request body is not valid base64") from exc
    else:
        raw = body.encode("utf-8")
    if not raw or len(raw) > MAX_BODY_BYTES:
        raise RequestError("CSV upload must be between 1 byte and 1 MB")
    return raw


def _load_profiles() -> dict[str, dict[str, Any]]:
    # An environment override is useful for controlled tests; production uses a
    # reviewed, packaged file to avoid Lambda's 4 KB aggregate environment limit.
    override = os.getenv("IMPORT_PROFILES_JSON")
    try:
        if override is not None:
            profiles = json.loads(override)
        else:
            profile_path = Path(__file__).resolve().parents[1] / "data" / "import-profiles.json"
            profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("server import profile configuration is missing or invalid") from exc
    if not isinstance(profiles, dict):
        raise TypeError("IMPORT_PROFILES_JSON must be an object")
    for key, profile in profiles.items():
        if not PROFILE_ID.fullmatch(key) or not isinstance(profile, dict):
            raise RuntimeError("import profile configuration is invalid")
        required = {"entity_type", "source_system", "source_id_column", "field_mapping"}
        if not required.issubset(profile) or not isinstance(profile["field_mapping"], dict):
            raise RuntimeError(f"import profile {key} is incomplete")
        if profile["entity_type"] not in {"customer", "contract", "revenue", "cost", "labour", "ticket", "sla_policy", "sla_measurement", "evidence"}:
            raise RuntimeError(f"import profile {key} has an unsupported entity type")
        if not profile["source_system"] or not profile["source_id_column"] or not profile["field_mapping"]:
            raise RuntimeError(f"import profile {key} has empty source mapping fields")
        if any(not isinstance(k, str) or not isinstance(v, str) for k, v in profile["field_mapping"].items()):
            raise RuntimeError(f"import profile {key} field mappings must be strings")
        currencies = profile.get("supported_currencies", ["INR"])
        if not isinstance(currencies, list) or not currencies or any(not isinstance(c, str) or not re.fullmatch(r"[A-Z]{3}", c) for c in currencies):
            raise RuntimeError(f"import profile {key} has an invalid currency allowlist")
    return profiles


def _dependencies() -> tuple[Any, Any, Any, Any, Any]:
    global _CACHED_DEPENDENCIES
    if _CACHED_DEPENDENCIES is not None:
        return _CACHED_DEPENDENCIES
    region = os.environ["AWS_REGION"]
    dynamodb = boto3.resource("dynamodb", region_name=region)
    table = dynamodb.Table(os.environ["DATA_TABLE_NAME"])
    s3 = boto3.client("s3", region_name=region)
    resolver = DynamoDbMembershipResolver(table)
    limiter = DynamoDbRateLimiter(table, int(os.getenv("TENANT_REQUESTS_PER_MINUTE", "10")), time.time)
    _CACHED_DEPENDENCIES = (table, s3, resolver, limiter, dynamodb)
    return _CACHED_DEPENDENCIES


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    request_id = getattr(context, "aws_request_id", None) or str(uuid.uuid4())
    tenant_id = None
    actor = None
    batch_id = None
    try:
        claims = _claims(event)
        actor = claims["sub"]
        requested_tenant = _header(event, "x-tenant-id")
        table, s3, resolver, limiter, _ = _dependencies()
        tenant_id = resolver.resolve(actor, requested_tenant)
        limiter.check(tenant_id)
        intelligence_response = handle_intelligence_route(
            event, tenant_id=tenant_id, actor_sub=actor, table=table, resolver=resolver,
        )
        if intelligence_response is not None:
            return intelligence_response
        cost_response = handle_cost_route(
            event, tenant_id=tenant_id, actor_sub=actor,
            table=table, s3=s3, membership_resolver=resolver,
        )
        if cost_response is not None:
            return cost_response
        # Membership grants visibility, not write access. Imports require a writer role.
        if resolver.role_for(actor, tenant_id) not in {"tenant_admin", "operator"}:
            raise AuthorizationError("the active tenant role cannot import records")
        content_type = _header(event, "content-type") or ""
        if content_type.split(";", 1)[0].strip().lower() != "text/csv":
            raise UnsupportedMediaType("content-type must be text/csv")
        if (_header(event, "content-encoding") or "identity").lower() != "identity":
            raise RequestError("compressed request bodies are not supported")
        entity_type = ((event.get("pathParameters") or {}).get("entityType") or "").lower()
        profile_id = _header(event, "x-import-profile") or ""
        if not PROFILE_ID.fullmatch(profile_id):
            raise RequestError("a valid X-Import-Profile is required")
        profile = _load_profiles().get(profile_id)
        if not profile or profile["entity_type"] != entity_type:
            raise RequestError("import profile is not configured for this entity type")
        payload = _body_bytes(event)
        repository = DynamoDbRepository(table)
        archive = S3RawUploadArchive(s3, os.environ["UPLOAD_BUCKET_NAME"])
        global _CACHED_SCHEMA
        if _CACHED_SCHEMA is None:
            schema_path = Path(__file__).resolve().parents[1] / "data" / "canonical-v1.schema.json"
            _CACHED_SCHEMA = json.loads(schema_path.read_text(encoding="utf-8"))
        schema = _CACHED_SCHEMA
        ingestor = CsvIngestor(schema=schema, repository=repository, archive=archive)
        spec = CsvImportSpec(
            entity_type=entity_type,
            field_mapping=profile["field_mapping"],
            source_system=profile["source_system"],
            source_id_column=profile["source_id_column"],
            tenant_id=tenant_id,
            supported_currencies=frozenset(profile.get("supported_currencies", ["INR"])),
        )
        result = ingestor.import_csv(payload, spec)
        batch_id = result.batch_id
        status_code = 200 if result.status == "accepted" else 409 if result.status == "conflict" else 422
        LOGGER.info(json.dumps({"event": "csv_import", "request_id": request_id, "tenant_id": tenant_id,
                                "actor_sub": actor, "batch_id": batch_id, "entity_type": entity_type,
                                "status": result.status, "rows_seen": result.rows_seen, "inserted": result.inserted,
                                "duplicates": result.duplicates, "file_sha256": result.file_sha256}))
        return _json_response(status_code, {
            "request_id": request_id, "batch_id": batch_id, "entity_type": result.entity_type,
            "status": result.status, "rows_seen": result.rows_seen, "inserted": result.inserted,
            "duplicates": result.duplicates,
            "errors": [{"row": e.row_number, "field": e.field, "message": e.message} for e in result.errors],
        })
    except ApiError as exc:
        LOGGER.warning(json.dumps({"event": "api_rejected", "request_id": request_id, "tenant_id": tenant_id,
                                   "actor_sub": actor, "code": exc.code}))
        return _json_response(exc.status_code, {"request_id": request_id, "error": {"code": exc.code, "message": str(exc)}})
    except CsvFormatError as exc:
        return _json_response(422, {"request_id": request_id, "error": {"code": "invalid_csv", "message": str(exc)}})
    except IdempotencyConflict as exc:
        return _json_response(409, {"request_id": request_id, "error": {"code": "import_conflict", "message": str(exc)}})
    except AccountConnectionError as exc:
        LOGGER.error(json.dumps({"event": "account_connection_error", "request_id": request_id,
                                 "tenant_id": tenant_id, "actor_sub": actor, "error_type": type(exc).__name__}))
        return _json_response(503, {"request_id": request_id, "error": {"code": "account_connection_unavailable", "message": "AWS account connection is temporarily unavailable"}})
    except (CostExplorerPersistenceUnavailable, CostExplorerUnavailable) as exc:
        LOGGER.error(json.dumps({"event": "cost_sync_unavailable", "request_id": request_id,
                                 "tenant_id": tenant_id, "actor_sub": actor, "error_type": type(exc).__name__}))
        return _json_response(503, {"request_id": request_id, "error": {"code": "cost_sync_unavailable", "message": "AWS cost synchronization is temporarily unavailable"}})
    except RepositoryError as exc:
        LOGGER.error(json.dumps({"event": "import_persistence_error", "request_id": request_id, "tenant_id": tenant_id,
                                 "actor_sub": actor, "batch_id": batch_id, "error_type": type(exc).__name__}))
        return _json_response(503, {"request_id": request_id, "error": {"code": "persistence_unavailable", "message": "import persistence is temporarily unavailable"}})
    except Exception as exc:  # noqa: BLE001 - generic boundary must hide provider details
        # Provider exception text can contain sensitive response details; log type only.
        LOGGER.error(json.dumps({"event": "api_internal_error", "request_id": request_id,
                                 "tenant_id": tenant_id, "actor_sub": actor,
                                 "batch_id": batch_id, "error_type": type(exc).__name__}))
        return _json_response(500, {"request_id": request_id, "error": {"code": "internal_error", "message": "request could not be completed"}})
