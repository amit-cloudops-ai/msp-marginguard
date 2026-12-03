# ruff: noqa: I001
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from marginguard.ingestion import (
    CsvImportSpec,
    CsvIngestor,
    DynamoDbRepository,
    InMemoryRepository,
    RepositoryReferenceValidator,
)
from marginguard.ingestion.errors import CsvFormatError, RepositoryError


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads((ROOT / "schemas/canonical-v1.schema.json").read_text(encoding="utf-8"))
EXAMPLES = json.loads((ROOT / "schemas/examples/canonical-v1.example.json").read_text(encoding="utf-8"))["records"]
FIXED_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def make_ingestor(repository=None, reference_validator=None):
    repository = repository or InMemoryRepository()
    return CsvIngestor(
        schema=SCHEMA,
        repository=repository,
        reference_validator=reference_validator,
        clock=lambda: FIXED_NOW,
    ), repository


def customer_csv(source_id="crm-001", customer_code="ACME-01", display_name="Acme"):
    return (
        "source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\n"
        f"{source_id},{customer_code},Acme Manufacturing Pvt Ltd,{display_name},active,INR,Asia/Kolkata\n"
    ).encode()


def customer_spec(tenant="tenant_a"):
    return CsvImportSpec(
        entity_type="customer",
        field_mapping={
            "customer_code": "customer_code",
            "legal_name": "legal_name",
            "display_name": "display_name",
            "status": "status",
            "billing_currency": "billing_currency",
            "timezone": "timezone",
        },
        source_system="crm",
        source_id_column="source_id",
        tenant_id=tenant,
    )


def test_customer_csv_import_persists_canonical_tenant_record():
    ingestor, repository = make_ingestor()
    result = ingestor.import_csv(customer_csv(), customer_spec())
    assert result.status == "accepted"
    assert (result.rows_seen, result.inserted, result.duplicates) == (1, 1, 0)
    stored = repository.get("tenant_a", "customer", next(iter(repository._records))[2])
    assert stored["customer_code"] == "ACME-01"
    assert stored["tenant_id"] == "tenant_a"
    assert "_entity_type" not in stored


def test_reimport_is_idempotent_even_when_batch_and_generated_ids_change():
    ingestor, _ = make_ingestor()
    first = ingestor.import_csv(customer_csv(), customer_spec())
    second = ingestor.import_csv(customer_csv(), customer_spec())
    assert first.inserted == 1
    assert second.status == "accepted"
    assert second.inserted == 0
    assert second.duplicates == 1


def test_import_result_contains_source_file_hash():
    ingestor, _ = make_ingestor()
    payload = customer_csv()
    result = ingestor.import_csv(payload, customer_spec())
    import hashlib

    assert result.file_sha256 == hashlib.sha256(payload).hexdigest()
    assert result.archive_uri is None


def test_same_source_identity_with_changed_payload_is_conflict():
    ingestor, repository = make_ingestor()
    assert ingestor.import_csv(customer_csv(), customer_spec()).status == "accepted"
    result = ingestor.import_csv(customer_csv(display_name="Changed Acme"), customer_spec())
    assert result.status == "conflict"
    assert len(repository._records) == 1


def test_natural_customer_key_is_unique_within_tenant_and_batch_atomic():
    ingestor, repository = make_ingestor()
    payload = (
        b"source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\n"
        b"crm-1,ACME,Acme Pvt Ltd,Acme,active,INR,Asia/Kolkata\n"
        b"crm-2,acme,Acme Pvt Ltd,Acme Duplicate,active,INR,Asia/Kolkata\n"
    )
    result = ingestor.import_csv(payload, customer_spec())
    assert result.status == "conflict"
    assert result.inserted == 0
    assert repository._records == {}


def test_customer_codes_are_unique_per_tenant_not_globally():
    ingestor, repository = make_ingestor()
    assert ingestor.import_csv(customer_csv(), customer_spec("tenant_a")).inserted == 1
    assert ingestor.import_csv(customer_csv(), customer_spec("tenant_b")).inserted == 1
    assert len(repository._records) == 2
    assert repository.get("tenant_b", "customer", "not-the-id") is None


def test_tenant_id_column_is_rejected_even_when_blank():
    ingestor, _ = make_ingestor()
    payload = b"tenant_id,source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\n"
    with pytest.raises(CsvFormatError, match="tenant_id column is forbidden"):
        ingestor.import_csv(payload, customer_spec())


def test_tenant_identity_is_server_supplied_and_validated():
    ingestor, _ = make_ingestor()
    with pytest.raises(CsvFormatError, match="trusted tenant context"):
        ingestor.import_csv(customer_csv(), customer_spec(" "))


def test_unknown_field_mapping_is_rejected_before_any_write():
    ingestor, repository = make_ingestor()
    spec = CsvImportSpec(
        entity_type="customer",
        field_mapping={"customer_code": "customer_code", "oops": "tenant_id"},
        source_system="crm",
        source_id_column="source_id",
        tenant_id="tenant_a",
    )
    with pytest.raises(CsvFormatError, match="generated by the server"):
        ingestor.import_csv(b"source_id,customer_code,oops\n1,A,tenant_a\n", spec)
    assert repository._records == {}


def test_invalid_row_rejects_entire_file_without_partial_persistence():
    ingestor, repository = make_ingestor()
    payload = (
        b"source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\n"
        b"crm-1,GOOD,Good Pvt Ltd,Good,active,INR,Asia/Kolkata\n"
        b"crm-2,BAD,Bad Pvt Ltd,Bad,not-a-status,INR,Asia/Kolkata\n"
    )
    result = ingestor.import_csv(payload, customer_spec())
    assert result.status == "rejected"
    assert result.inserted == 0
    assert result.errors
    assert repository._records == {}


def test_currency_allowlist_is_enforced_beyond_schema_shape():
    ingestor, _ = make_ingestor()
    payload = customer_csv().replace(b",INR,", b",XYZ,")
    spec = CsvImportSpec(**{**customer_spec().__dict__, "supported_currencies": frozenset({"INR"})})
    result = ingestor.import_csv(payload, spec)
    assert result.status == "rejected"
    assert "allowlist" in result.errors[0].message


def test_contract_reference_must_exist_in_same_tenant():
    repository = InMemoryRepository()
    validator = RepositoryReferenceValidator(repository)
    ingestor, _ = make_ingestor(repository, validator)
    headers = (
        "source_id,customer_id,contract_number,status,service_start,billing_model,currency,"
        "recurring_revenue,revenue_period,services,cost_allocation_policy\n"
    )
    row = (
        "contract-source,missing-customer,MSP-1,active,2026-01-01,fixed,INR,1000.00,monthly,"
        '"[{""service_code"":""CLOUD"",""name"":""Cloud""}]",direct_only\n'
    )
    result = ingestor.import_csv((headers + row).encode(), CsvImportSpec(
        entity_type="contract",
        field_mapping={
            "customer_id": "customer_id", "contract_number": "contract_number", "status": "status",
            "service_start": "service_start", "billing_model": "billing_model", "currency": "currency",
            "recurring_revenue": "recurring_revenue", "revenue_period": "revenue_period",
            "services": "services", "cost_allocation_policy": "cost_allocation_policy",
        },
        source_system="contracts", source_id_column="source_id", tenant_id="tenant_a",
    ))
    assert result.status == "rejected"
    assert "does not exist in this tenant" in result.errors[0].message


def test_contract_import_succeeds_after_customer_exists():
    repository = InMemoryRepository()
    ingestor, _ = make_ingestor(repository, RepositoryReferenceValidator(repository))
    customer = EXAMPLES["customer"]
    repository.put_many_atomic("tenant_a", [{**customer, "tenant_id": "tenant_a", "_entity_type": "customer"}])
    payload = (
        b"source_id,customer_id,contract_number,status,service_start,billing_model,currency,"
        b"recurring_revenue,revenue_period,services,cost_allocation_policy\n"
        b'source-1,customer_001,MSP-1,active,2026-01-01,fixed,INR,1000.00,monthly,'
        b'"[{""service_code"":""CLOUD"",""name"":""Cloud""}]",direct_only\n'
    )
    spec = CsvImportSpec(
        entity_type="contract",
        field_mapping={
            "customer_id": "customer_id", "contract_number": "contract_number", "status": "status",
            "service_start": "service_start", "billing_model": "billing_model", "currency": "currency",
            "recurring_revenue": "recurring_revenue", "revenue_period": "revenue_period",
            "services": "services", "cost_allocation_policy": "cost_allocation_policy",
        },
        source_system="contracts", source_id_column="source_id", tenant_id="tenant_a",
    )
    assert ingestor.import_csv(payload, spec).inserted == 1


def test_bad_utf8_and_oversized_upload_are_rejected():
    ingestor, _ = make_ingestor()
    with pytest.raises(CsvFormatError, match="UTF-8"):
        ingestor.import_csv(b"\xff", customer_spec())
    with pytest.raises(CsvFormatError, match="1 MB"):
        ingestor.import_csv(b"x" * 1_000_001, customer_spec())


def test_duplicate_headers_and_overflow_columns_are_rejected():
    ingestor, _ = make_ingestor()
    with pytest.raises(CsvFormatError, match="duplicate columns"):
        ingestor.import_csv(b"source_id,source_id\na,b\n", customer_spec())
    with pytest.raises(CsvFormatError, match="more values"):
        ingestor.import_csv(b"source_id,customer_code\na,b,c\n", customer_spec())


def test_boolean_and_integer_values_are_strictly_parsed():
    from marginguard.ingestion.csv_import import CsvIngestor

    assert CsvIngestor._parse_value("true", {"type": "boolean"}, "billable") is True
    with pytest.raises(ValueError, match="true or false"):
        CsvIngestor._parse_value("yes", {"type": "boolean"}, "billable")
    with pytest.raises(ValueError, match="non-negative integer"):
        CsvIngestor._parse_value("-1", {"type": "integer"}, "count")
    assert CsvIngestor._parse_value("1", {"type": ["integer", "null"]}, "calculation_version") == 1
    assert CsvIngestor._parse_value("null", {"type": ["integer", "null"]}, "calculation_version") is None


class FakeArchive:
    def __init__(self):
        self.calls = []

    def archive(self, tenant_id, batch_id, payload, sha256):
        self.calls.append((tenant_id, batch_id, payload, sha256))
        return f"s3://private-bucket/tenants/{tenant_id}/imports/{batch_id}/{sha256}.csv"


def test_archive_is_called_only_after_full_validation_and_uri_is_recorded():
    archive = FakeArchive()
    repository = InMemoryRepository()
    ingestor = CsvIngestor(schema=SCHEMA, repository=repository, archive=archive, clock=lambda: FIXED_NOW)
    result = ingestor.import_csv(customer_csv(), customer_spec())
    assert result.status == "accepted"
    assert result.archive_uri.startswith("s3://private-bucket/tenants/tenant_a/")
    stored = next(iter(repository._records.values()))
    assert stored["source"]["uri"] == result.archive_uri
    assert stored["source"]["content_hash"] == result.file_sha256


class FakeDynamoClient:
    def __init__(self):
        self.calls = []

    def transact_write_items(self, **kwargs):
        self.calls.append(kwargs)


class FakeTable:
    name = "margin-guard-test"

    def __init__(self):
        self.items = {}
        self.meta = type("Meta", (), {"client": FakeDynamoClient()})()

    def get_item(self, Key, ConsistentRead=False):
        return {"Item": self.items[tuple(Key.values())]} if tuple(Key.values()) in self.items else {}


def test_dynamodb_adapter_uses_tenant_partition_and_atomic_transaction():
    table = FakeTable()
    repo = DynamoDbRepository(table)
    record = {**EXAMPLES["customer"], "tenant_id": "tenant_a", "_entity_type": "customer"}
    result = repo.put_many_atomic("tenant_a", [record])
    assert result == {"inserted": 1, "duplicates": 0}
    actions = table.meta.client.calls[0]["TransactItems"]
    assert len(actions) == 3
    assert all(action["Put"]["Item"]["PK"]["S"] == "TENANT#tenant_a" for action in actions)
    assert actions[0]["Put"]["Item"]["SK"]["S"].startswith("CUSTOMER#")


def test_dynamodb_adapter_rejects_cross_tenant_write_before_transaction():
    table = FakeTable()
    repo = DynamoDbRepository(table)
    record = {**EXAMPLES["customer"], "tenant_id": "tenant_b", "_entity_type": "customer"}
    with pytest.raises(RepositoryError, match="does not match"):
        repo.put_many_atomic("tenant_a", [record])
    assert table.meta.client.calls == []


def test_archived_reimport_remains_idempotent_when_s3_uri_changes():
    archive = FakeArchive()
    ingestor, repository = make_ingestor()
    ingestor._archive = archive
    first = ingestor.import_csv(customer_csv(), customer_spec())
    second = ingestor.import_csv(customer_csv(), customer_spec())
    assert first.archive_uri != second.archive_uri
    assert second.duplicates == 1
    assert len(repository._records) == 1


def test_archive_failure_prevents_all_canonical_writes():
    from marginguard.ingestion.errors import RepositoryError

    class BrokenArchive:
        def archive(self, tenant_id, batch_id, payload, sha256):
            raise RepositoryError("archive unavailable")

    repository = InMemoryRepository()
    ingestor = CsvIngestor(schema=SCHEMA, repository=repository, archive=BrokenArchive(), clock=lambda: FIXED_NOW)
    with pytest.raises(RepositoryError, match="archive unavailable"):
        ingestor.import_csv(customer_csv(), customer_spec())
    assert repository._records == {}


def test_s3_archive_uses_tenant_scoped_key_and_server_side_encryption():
    from marginguard.ingestion import S3RawUploadArchive
    import hashlib

    class FakeS3:
        def __init__(self):
            self.request = None

        def put_object(self, **kwargs):
            self.request = kwargs

    client = FakeS3()
    archive = S3RawUploadArchive(client, "private-margin-uploads", "kms-key-arn")
    payload = b"source,cost\n1,100.00\n"
    digest = hashlib.sha256(payload).hexdigest()
    uri = archive.archive("tenant_a", "batch_001", payload, digest)
    assert uri.startswith("s3://private-margin-uploads/tenants/tenant_a/imports/")
    assert client.request["ServerSideEncryption"] == "aws:kms"
    assert client.request["SSEKMSKeyId"] == "kms-key-arn"
    assert "ACL" not in client.request
    assert client.request["Metadata"]["sha256"] == digest


@pytest.mark.parametrize(
    "entity_type",
    ["customer", "contract", "cost", "labour", "ticket", "sla_policy", "sla_measurement", "evidence"],
)
def test_all_canonical_entity_types_accept_schema_valid_csv(entity_type):
    import csv
    import io

    example = EXAMPLES[entity_type]
    envelope_fields = {"schema_version", "tenant_id", "id", "created_at", "updated_at", "source"}
    field_mapping = {field_name: field_name for field_name in example if field_name not in envelope_fields}
    headers = ["source_id", *field_mapping]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=headers)
    writer.writeheader()
    row = {"source_id": example["source"]["record_id"]}
    for field_name in field_mapping:
        value = example[field_name]
        row[field_name] = "" if value is None else json.dumps(value) if isinstance(value, (dict, list)) else str(value)
    writer.writerow(row)

    references = {
        "customer": EXAMPLES["customer"],
        "contract": EXAMPLES["contract"],
        "ticket": EXAMPLES["ticket"],
        "sla_policy": EXAMPLES["sla_policy"],
        "cost": EXAMPLES["cost"],
    }
    ingestor, repository = make_ingestor(
        reference_validator=lambda tenant, kind, record_id, field: references[kind]
    )
    spec = CsvImportSpec(
        entity_type=entity_type,
        field_mapping=field_mapping,
        source_system="synthetic_fixture",
        source_id_column="source_id",
        tenant_id="tenant_demo",
    )
    result = ingestor.import_csv(output.getvalue().encode("utf-8"), spec)
    assert result.status == "accepted", result.errors
    assert result.inserted == 1
    assert len(repository._records) == 1


def test_reference_repository_outage_is_not_misreported_as_invalid_csv():
    class BrokenReferenceRepository(InMemoryRepository):
        def get(self, tenant_id, entity_type, record_id):
            raise RepositoryError("database unavailable")

    repository = BrokenReferenceRepository()
    ingestor, _ = make_ingestor(repository, RepositoryReferenceValidator(repository))
    payload = (
        b"source_id,customer_id,contract_number,status,service_start,billing_model,currency,"
        b"recurring_revenue,revenue_period,services,cost_allocation_policy\n"
        b'contract-source,customer-1,MSP-1,active,2026-01-01,fixed,INR,1000.00,monthly,'
        b'"[{""service_code"":""CLOUD"",""name"":""Cloud""}]",direct_only\n'
    )
    spec = CsvImportSpec(
        entity_type="contract",
        field_mapping={
            "customer_id": "customer_id", "contract_number": "contract_number", "status": "status",
            "service_start": "service_start", "billing_model": "billing_model", "currency": "currency",
            "recurring_revenue": "recurring_revenue", "revenue_period": "revenue_period",
            "services": "services", "cost_allocation_policy": "cost_allocation_policy",
        },
        source_system="contracts", source_id_column="source_id", tenant_id="tenant_a",
    )
    with pytest.raises(RepositoryError, match="database unavailable"):
        ingestor.import_csv(payload, spec)


def test_revenue_csv_import_requires_same_tenant_customer_and_contract():
    repository = InMemoryRepository()
    ingestor, _ = make_ingestor(repository, RepositoryReferenceValidator(repository))
    customer = {**EXAMPLES["customer"], "tenant_id": "tenant_a", "_entity_type": "customer"}
    contract = {**EXAMPLES["contract"], "tenant_id": "tenant_a", "_entity_type": "contract"}
    repository.put_many_atomic("tenant_a", [customer, contract])
    payload = (
        b"source_id,customer_id,contract_id,period,occurred_at,revenue_type,amount,currency,description\n"
        b"invoice-line-1,customer_001,contract_001,2026-11,2026-11-20T10:00:00Z,usage,12500.00,INR,Usage revenue\n"
    )
    spec = CsvImportSpec(
        entity_type="revenue",
        field_mapping={
            "customer_id": "customer_id", "contract_id": "contract_id",
            "period": "period", "occurred_at": "occurred_at",
            "revenue_type": "revenue_type", "amount": "amount",
            "currency": "currency", "description": "description",
        },
        source_system="billing", source_id_column="source_id", tenant_id="tenant_a",
    )
    result = ingestor.import_csv(payload, spec)
    assert result.status == "accepted"
    assert result.inserted == 1
    saved = repository.list("tenant_a", "revenue")[0]
    assert saved["amount"] == "12500.00"
    assert saved["contract_id"] == "contract_001"


def test_csv_import_treats_spreadsheet_formula_prefix_as_untrusted_text():
    # Import stores inert strings; it never evaluates spreadsheet formulas.
    # Any future CSV export must neutralize these values before release.
    ingestor, repository = make_ingestor()
    payload = (
        b'source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\\n'
        b'crm-formula,FORMULA,"=HYPERLINK(""https://attacker.invalid"",""open"")",=1+1,active,INR,Asia/Kolkata\\n'
    )
    result = ingestor.import_csv(payload, customer_spec())
    assert result.status == "accepted"
    saved = repository.list("tenant_a", "customer")[0]
    assert saved["legal_name"].startswith("=HYPERLINK(")
    assert saved["display_name"] == "=1+1"
