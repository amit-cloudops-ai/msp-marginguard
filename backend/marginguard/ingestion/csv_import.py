"""Strict, schema-driven CSV import boundary for canonical v1 records."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator, FormatChecker

from .errors import CsvFormatError, IdempotencyConflict, IngestionError, RepositoryError
from .repository import Repository, RepositoryReferenceValidator
from .archive import S3RawUploadArchive

ENTITY_TYPES = frozenset({
    "customer", "contract", "cost", "labour", "ticket",
    "sla_policy", "sla_measurement", "evidence",
})
MAX_UPLOAD_BYTES = 1_000_000
MAX_ROWS = 33
MAX_FIELD_CHARS = 20_000
MAX_COLUMNS = 100


@dataclass(frozen=True)
class CsvImportSpec:
    entity_type: str
    field_mapping: dict[str, str]  # CSV header -> canonical field name
    source_system: str
    source_id_column: str
    # This value must be constructed from authenticated server context.
    tenant_id: str
    retrieved_at: str | None = None
    supported_currencies: frozenset[str] = frozenset({"INR", "USD", "EUR", "GBP"})
    max_rows: int = MAX_ROWS


@dataclass(frozen=True)
class ImportRowError:
    row_number: int
    field: str
    message: str


@dataclass(frozen=True)
class CsvImportResult:
    entity_type: str
    tenant_id: str
    batch_id: str
    status: str
    rows_seen: int
    inserted: int
    duplicates: int
    errors: tuple[ImportRowError, ...] = field(default_factory=tuple)
    file_sha256: str | None = None
    archive_uri: str | None = None


class CsvIngestor:
    def __init__(
        self,
        *,
        schema: dict[str, Any],
        repository: Repository,
        reference_validator: Callable[[str, str, str, str], dict[str, Any]] | None = None,
        clock: Callable[[], datetime] | None = None,
        archive: S3RawUploadArchive | None = None,
    ) -> None:
        Draft202012Validator.check_schema(schema)
        self._schema = schema
        self._repository = repository
        self._reference_validator = reference_validator or RepositoryReferenceValidator(repository)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._archive = archive

    def import_csv(self, payload: bytes, spec: CsvImportSpec) -> CsvImportResult:
        self._validate_spec(payload, spec)
        batch_id = str(uuid.uuid4())
        file_sha256 = hashlib.sha256(payload).hexdigest()
        now = self._now()
        retrieved_at = spec.retrieved_at or now
        try:
            retrieved = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
            if retrieved.tzinfo is None:
                raise ValueError("timezone offset required")
        except ValueError as exc:
            raise CsvFormatError("retrieved_at must be an offset-aware RFC 3339 timestamp") from exc
        try:
            decoded = payload.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise CsvFormatError("CSV must be UTF-8 encoded") from exc
        if not decoded.strip():
            raise CsvFormatError("CSV file is empty")
        try:
            reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
            headers = reader.fieldnames
            if not headers or any(not h or h.strip() != h for h in headers):
                raise CsvFormatError("CSV headers must be present and have no surrounding whitespace")
            if len(headers) > MAX_COLUMNS or len(set(headers)) != len(headers):
                raise CsvFormatError("CSV contains too many or duplicate columns")
            if spec.source_id_column not in headers:
                raise CsvFormatError("configured source ID column is missing")
            if "tenant_id" in headers:
                raise CsvFormatError("tenant_id column is forbidden; tenant identity comes from authenticated server context")
            reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
            rows = list(reader)
        except csv.Error as exc:
            raise CsvFormatError("CSV syntax is invalid") from exc
        if len(rows) > spec.max_rows:
            raise CsvFormatError(f"CSV exceeds the atomic import limit of {spec.max_rows} rows")
        if any(None in row for row in rows):
            raise CsvFormatError("CSV contains rows with more values than the header")
        if any(len(value or "") > MAX_FIELD_CHARS for row in rows for value in row.values()):
            raise CsvFormatError("CSV contains a field exceeding the maximum length")
        if not rows:
            raise CsvFormatError("CSV contains a header but no data rows")

        entity_schema = self._schema["$defs"][spec.entity_type]
        properties = self._flatten_properties(entity_schema)
        mapped_fields = set(spec.field_mapping.values())
        forbidden = {"tenant_id", "id", "schema_version", "created_at", "updated_at", "source", "external_refs"}
        if mapped_fields & forbidden:
            raise CsvFormatError("tenant and canonical envelope fields are generated by the server")
        unknown = mapped_fields - set(properties)
        if unknown:
            raise CsvFormatError(f"unknown canonical field mapping: {sorted(unknown)[0]}")
        if len(set(spec.field_mapping.values())) != len(spec.field_mapping):
            raise CsvFormatError("multiple CSV columns cannot map to the same canonical field")
        if set(spec.field_mapping) - set(headers):
            raise CsvFormatError("a configured source column is missing from the CSV")

        records: list[dict[str, Any]] = []
        errors: list[ImportRowError] = []
        for index, row in enumerate(rows, start=2):
            try:
                record = self._build_record(row, spec, properties, batch_id, now, retrieved_at)
                validation_errors = sorted(
                    self._validator_for(spec.entity_type).iter_errors(record),
                    key=lambda error: list(error.absolute_path),
                )
                if validation_errors:
                    for error in validation_errors:
                        field_name = ".".join(str(part) for part in error.absolute_path) or "record"
                        errors.append(ImportRowError(index, field_name, error.message[:300]))
                    continue
                self._validate_domain(record, spec)
                if self._reference_validator:
                    self._validate_references(record, spec.tenant_id, spec.entity_type)
                record["_entity_type"] = spec.entity_type  # private repository metadata; removed before persistence
                records.append(record)
            except (IngestionError, ValueError, TypeError, InvalidOperation, ZoneInfoNotFoundError) as exc:
                errors.append(ImportRowError(index, "row", str(exc)[:300]))
        if errors:
            return CsvImportResult(spec.entity_type, spec.tenant_id, batch_id, "rejected", len(rows), 0, 0,
                                   tuple(errors), file_sha256)
        archive_uri = None
        if self._archive:
            try:
                archive_uri = self._archive.archive(spec.tenant_id, batch_id, payload, file_sha256)
            except IngestionError:
                raise
            except Exception as exc:
                raise CsvFormatError("source archive failed; no canonical records were persisted") from exc
        for record in records:
            record["source"]["content_hash"] = file_sha256
            if archive_uri:
                record["source"]["uri"] = archive_uri
        try:
            outcome = self._repository.put_many_atomic(spec.tenant_id, records)
        except (IdempotencyConflict, RepositoryError) as exc:
            return CsvImportResult(spec.entity_type, spec.tenant_id, batch_id, "conflict", len(rows), 0, 0,
                                   (ImportRowError(0, "source_identity", str(exc)),), file_sha256, archive_uri)
        return CsvImportResult(spec.entity_type, spec.tenant_id, batch_id, "accepted", len(rows),
                               outcome["inserted"], outcome["duplicates"], (), file_sha256, archive_uri)

    def _validate_spec(self, payload: bytes, spec: CsvImportSpec) -> None:
        if not isinstance(payload, bytes) or len(payload) > MAX_UPLOAD_BYTES:
            raise CsvFormatError("upload must be bytes and no larger than 1 MB")
        if not isinstance(spec, CsvImportSpec):
            raise TypeError("spec must be a CsvImportSpec")
        if spec.entity_type not in ENTITY_TYPES or spec.entity_type not in self._schema["$defs"]:
            raise CsvFormatError("unsupported canonical entity type")
        if not spec.tenant_id or spec.tenant_id.strip() != spec.tenant_id:
            raise CsvFormatError("trusted tenant context is required")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", spec.tenant_id):
            raise CsvFormatError("tenant context has an invalid identifier")
        if not isinstance(spec.field_mapping, dict) or not spec.field_mapping:
            raise CsvFormatError("an explicit non-empty CSV field mapping is required")
        if not spec.source_system or len(spec.source_system) > 64:
            raise CsvFormatError("source_system must be 1–64 characters")
        if isinstance(spec.max_rows, bool) or not isinstance(spec.max_rows, int) or spec.max_rows < 1 or spec.max_rows > MAX_ROWS:
            raise CsvFormatError(f"max_rows must be between 1 and {MAX_ROWS}")
        if not spec.supported_currencies:
            raise CsvFormatError("a non-empty supported currency allowlist is required")
        if any(not re.fullmatch(r"[A-Z]{3}", code) for code in spec.supported_currencies):
            raise CsvFormatError("currency allowlist must contain uppercase three-letter codes")

    def _now(self) -> str:
        value = self._clock()
        if value.tzinfo is None:
            raise CsvFormatError("clock must return a timezone-aware datetime")
        return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")

    def _flatten_properties(self, entity_schema: dict[str, Any]) -> dict[str, Any]:
        result = dict(self._schema["$defs"]["base"]["properties"])
        for branch in entity_schema.get("allOf", []):
            if branch.get("$ref") == "#/$defs/base":
                continue
            result.update(branch.get("properties", {}))
        return result

    def _validator_for(self, entity_type: str) -> Draft202012Validator:
        return Draft202012Validator({
            "$schema": self._schema["$schema"],
            "$defs": self._schema["$defs"],
            "$ref": f"#/$defs/{entity_type}",
        }, format_checker=FormatChecker())

    def _build_record(
        self, row: dict[str, str], spec: CsvImportSpec, properties: dict[str, Any],
        batch_id: str, now: str, retrieved_at: str,
    ) -> dict[str, Any]:
        source_id = (row.get(spec.source_id_column) or "").strip()
        if not source_id or len(source_id) > 256:
            raise ValueError("source record ID is required and limited to 256 characters")
        record: dict[str, Any] = {
            "schema_version": "1.0", "tenant_id": spec.tenant_id, "id": str(uuid.uuid4()),
            "created_at": now, "updated_at": now,
            "source": {"system": spec.source_system, "record_id": source_id,
                       "retrieved_at": retrieved_at, "import_batch_id": batch_id},
        }
        for column, field_name in spec.field_mapping.items():
            raw = row.get(column)
            if raw is None or raw == "":
                continue
            record[field_name] = self._parse_value(raw, properties[field_name], field_name)
        if spec.entity_type == "evidence" and "content_hash" in record:
            pass
        return record

    @staticmethod
    def _parse_value(raw: str, definition: dict[str, Any], field_name: str) -> Any:
        if len(raw) > MAX_FIELD_CHARS:
            raise ValueError(f"{field_name} exceeds maximum field length")
        expected = definition.get("type")
        if expected == "array" or expected == "object" or "$ref" in definition:
            if raw in {"null", "NULL"} and "null" in (expected if isinstance(expected, list) else []):
                return None
            if expected in {"array", "object"}:
                try:
                    return json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{field_name} must contain valid JSON") from exc
            # Decimal/currency/id references are strings in the canonical schema.
            return raw
        if isinstance(expected, list) and "null" in expected and raw.lower() == "null":
            return None
        if expected == "boolean":
            values = {"true": True, "false": False}
            if raw.lower() not in values:
                raise ValueError(f"{field_name} must be true or false")
            return values[raw.lower()]
        if expected == "integer":
            if not re.fullmatch(r"0|[1-9][0-9]*", raw):
                raise ValueError(f"{field_name} must be a non-negative integer")
            return int(raw)
        if expected == "number":
            try:
                value = Decimal(raw)
            except InvalidOperation as exc:
                raise ValueError(f"{field_name} must be a decimal number") from exc
            if not value.is_finite():
                raise ValueError(f"{field_name} must be finite")
            return str(value)
        if raw != raw.strip():
            raise ValueError(f"{field_name} must not contain surrounding whitespace")
        return raw

    def _validate_domain(self, record: dict[str, Any], spec: CsvImportSpec) -> None:
        if "currency" in record and record["currency"] not in spec.supported_currencies:
            raise ValueError(f"currency {record['currency']} is not in the configured allowlist")
        if "billing_currency" in record and record["billing_currency"] not in spec.supported_currencies:
            raise ValueError(f"billing_currency {record['billing_currency']} is not in the configured allowlist")
        if "timezone" in record:
            ZoneInfo(record["timezone"])
        if record.get("service_end") and record["service_end"] < record["service_start"]:
            raise ValueError("service_end cannot precede service_start")
        if "work_date" in record and "period" in record:
            # The work date is a local calendar date; ensure the month is consistent.
            if record["work_date"][:7] != record["period"]:
                raise ValueError("work_date month must match the declared reporting period")
        if record.get("extended_cost") is not None:
            expected = Decimal(record["hours"]) * Decimal(record["hourly_rate"])
            if Decimal(record["extended_cost"]) != expected or not record.get("calculation_version"):
                raise ValueError("extended_cost must equal hours × hourly_rate and include calculation_version")
        if record.get("customer_id") is not None and record.get("allocation_scope") in {"shared", "unallocated"}:
            raise ValueError("shared/unallocated cost cannot be assigned to a customer")

    def _validate_references(self, record: dict[str, Any], tenant_id: str, entity_type: str) -> None:
        refs = {
            "customer_id": "customer", "contract_id": "contract", "ticket_id": "ticket",
            "policy_id": "sla_policy", "subject_id": record.get("subject_type"),
        }
        resolved: dict[str, dict[str, Any]] = {}
        for field_name, entity_type in refs.items():
            value = record.get(field_name)
            if value and entity_type:
                resolved[field_name] = self._reference_validator(tenant_id, entity_type, value, field_name)

        customer = resolved.get("customer_id")
        contract = resolved.get("contract_id")
        policy = resolved.get("policy_id")
        ticket = resolved.get("ticket_id")
        if customer:
            expected_currency = customer.get("billing_currency")
            actual_currency = record.get("currency") or record.get("billing_currency")
            if actual_currency and expected_currency and actual_currency != expected_currency:
                raise ValueError("record currency must match the referenced customer billing currency in v1")
        if contract and record.get("customer_id") and contract.get("customer_id") != record["customer_id"]:
            raise ValueError("contract and record must belong to the same customer")
        if policy and record.get("customer_id") and policy.get("customer_id") != record["customer_id"]:
            raise ValueError("SLA policy and measurement must belong to the same customer")
        if ticket and record.get("customer_id") and ticket.get("customer_id") != record["customer_id"]:
            raise ValueError("ticket and referencing record must belong to the same customer")
        if entity_type == "sla_policy" and contract:
            if contract.get("customer_id") != record.get("customer_id"):
                raise ValueError("SLA policy customer must match its contract customer")
