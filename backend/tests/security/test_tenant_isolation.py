from types import SimpleNamespace

import pytest

from marginguard.ingestion.errors import RepositoryError
from marginguard.ingestion.repository import DynamoDbRepository, InMemoryRepository


class ReadTable:
    name = "security-test"

    def __init__(self):
        self.get_request = None
        self.query_request = None
        self.meta = SimpleNamespace(client=SimpleNamespace())

    def get_item(self, **kwargs):
        self.get_request = kwargs
        return {}

    def query(self, **kwargs):
        self.query_request = kwargs
        return {"Items": []}


def test_dynamodb_get_is_partitioned_by_authenticated_tenant():
    table = ReadTable()
    repository = DynamoDbRepository(table)
    assert repository.get("tenant-a", "customer", "customer-1") is None
    assert table.get_request["Key"] == {"PK": "TENANT#tenant-a", "SK": "CUSTOMER#customer-1"}


def test_dynamodb_list_is_partitioned_by_authenticated_tenant():
    table = ReadTable()
    repository = DynamoDbRepository(table)
    assert repository.list("tenant-a", "customer") == []
    assert table.query_request["ExpressionAttributeValues"][":pk"] == "TENANT#tenant-a"
    assert table.query_request["ExpressionAttributeValues"][":prefix"] == "CUSTOMER#"


def test_in_memory_reads_never_return_another_tenants_records():
    repository = InMemoryRepository()
    for tenant in ("tenant-a", "tenant-b"):
        repository.put_many_atomic(tenant, [{
            "_entity_type": "customer", "tenant_id": tenant, "id": tenant + "-customer",
            "source": {"system": "fixture", "record_id": tenant + "-customer"}
        }])
    assert repository.get("tenant-a", "customer", "tenant-b-customer") is None
    assert [row["tenant_id"] for row in repository.list("tenant-a", "customer")] == ["tenant-a"]


def test_dynamodb_write_rejects_cross_tenant_records_before_transaction():
    class Client:
        def __init__(self):
            self.called = False

        def transact_write_items(self, **kwargs):
            self.called = True

    table = ReadTable()
    table.meta.client = Client()
    repository = DynamoDbRepository(table)
    with pytest.raises(RepositoryError, match="does not match"):
        repository.put_many_atomic("tenant-a", [
            {"_entity_type": "customer", "tenant_id": "tenant-b", "id": "customer-b"}
        ])
    assert table.meta.client.called is False


def test_raw_upload_archive_uses_validated_tenant_prefix_and_server_side_encryption():
    from marginguard.ingestion.archive import S3RawUploadArchive

    class FakeS3:
        def put_object(self, **kwargs):
            self.request = kwargs

    client = FakeS3()
    archive = S3RawUploadArchive(client, "private-upload-bucket")
    uri = archive.archive("tenant-a", "batch-123", b"source,data\\n1,2\\n", "a" * 64)
    assert uri.startswith("s3://private-upload-bucket/tenants/tenant-a/imports/batch-123/")
    assert client.request["Key"].startswith("tenants/tenant-a/imports/")
    assert client.request["ServerSideEncryption"] == "AES256"


def test_raw_upload_archive_rejects_path_traversal_tenant_identifier():
    from marginguard.ingestion.archive import S3RawUploadArchive

    with pytest.raises(ValueError, match="invalid tenant identifier"):
        S3RawUploadArchive(object(), "private-upload-bucket").archive(
            "../tenant-b", "batch-123", b"data", "a" * 64
        )
