"""Domain errors for ingestion and persistence."""


class IngestionError(Exception):
    """Base class for safe-to-report ingestion failures."""


class CsvFormatError(IngestionError):
    """The uploaded CSV is malformed or violates the import contract."""


class IdempotencyConflict(IngestionError):
    """A source identity was re-used with different content."""


class ReferentialIntegrityError(IngestionError):
    """A referenced record is absent or belongs to another tenant."""


class RepositoryError(IngestionError):
    """Persistence failed without exposing provider-specific details."""


class NaturalKeyConflict(IdempotencyConflict):
    """A tenant-local business key is already claimed by another source record."""
