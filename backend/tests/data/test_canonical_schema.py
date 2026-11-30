# ruff: noqa: I001
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / "schemas" / "canonical-v1.schema.json"
EXAMPLE_PATH = ROOT / "schemas" / "examples" / "canonical-v1.example.json"
ENTITY_TYPES = (
    "customer",
    "contract",
    "revenue",
    "cost",
    "labour",
    "ticket",
    "sla_policy",
    "sla_measurement",
    "evidence",
)


def load_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def test_canonical_schema_is_valid_draft_2020_12():
    schema = load_schema()
    Draft202012Validator.check_schema(schema)


def test_synthetic_examples_validate_against_canonical_entities():
    schema = load_schema()
    examples = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    assert examples["fixture_version"] == "1.0"
    assert examples["label"].startswith("SYNTHETIC")
    assert set(examples["records"]) == set(ENTITY_TYPES)

    for entity_type in ENTITY_TYPES:
        entity_schema = {
            "$schema": schema["$schema"],
            "$defs": schema["$defs"],
            "$ref": f"#/$defs/{entity_type}",
        }
        validator = Draft202012Validator(entity_schema, format_checker=FormatChecker())
        errors = sorted(
            validator.iter_errors(examples["records"][entity_type]),
            key=lambda error: list(error.absolute_path),
        )
        assert not errors, (
            f"{entity_type} fixture failed schema validation: "
            + "; ".join(error.message for error in errors)
        )


def test_canonical_schema_has_tenant_scoped_core_entities():
    schema = load_schema()
    for entity_type in ENTITY_TYPES:
        entity = schema["$defs"][entity_type]
        required = set(schema["$defs"]["base"]["required"]) | set(entity["allOf"][1]["required"])
        assert {"schema_version", "tenant_id", "id", "source"} <= required
        assert entity["unevaluatedProperties"] is False


def test_schema_rejects_json_numbers_for_money_and_unknown_fields():
    schema = load_schema()
    examples = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    cost = examples["records"]["cost"].copy()
    cost["amount"] = 42000.25
    cost_validator = Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/cost"}
    )
    assert list(cost_validator.iter_errors(cost))

    customer = examples["records"]["customer"].copy()
    customer["surprise_field"] = "must not persist"
    customer_validator = Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/customer"}
    )
    assert list(customer_validator.iter_errors(customer))


def test_cost_allocation_scope_must_match_customer_and_method():
    schema = load_schema()
    examples = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    cost = examples["records"]["cost"].copy()
    cost["allocation_scope"] = "shared"
    cost["allocation_method"] = "direct"
    validator = Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/cost"}
    )
    assert list(validator.iter_errors(cost))


def test_negative_revenue_amount_is_allowed_only_for_adjustment_type():
    schema = load_schema()
    example = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))["records"]["revenue"].copy()
    validator = Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/revenue"}
    )
    adjustment = {**example, "revenue_type": "adjustment", "amount": "-125.00"}
    usage = {**example, "revenue_type": "usage", "amount": "-125.00"}
    assert not list(validator.iter_errors(adjustment))
    assert list(validator.iter_errors(usage))
