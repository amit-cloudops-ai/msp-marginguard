from decimal import Context, localcontext
from decimal import Decimal as D

import pytest

from marginguard.financial import (
    CALC_VERSION,
    Completeness,
    MarginInput,
    compute_labour_cost,
    compute_margin,
    round_for_presentation,
)


def mk(**kw):
    base = {
        "tenant_id": "t1", "customer_id": "c1", "period": "2026-11", "currency": "INR",
        "revenue": D(200000), "cloud_cost": D(50000), "labour_cost": D(80000),
        "other_direct_cost": D(10000), "sources": ("csv:contracts", "aws:cost-explorer"),
    }
    base.update(kw)
    return MarginInput(**base)


def test_basic_margin_is_exact_and_complete():
    result = compute_margin(mk())
    assert result.direct_costs == D(140000)
    assert result.gross_profit == D(60000)
    assert result.gross_margin_pct == D(30)
    assert result.completeness is Completeness.COMPLETE
    assert result.calc_version == CALC_VERSION


def test_calculation_does_not_round_money_or_percentage():
    result = compute_margin(mk(
        revenue=D(3), cloud_cost=D(1), labour_cost=D(0), other_direct_cost=D(0)
    ))
    assert result.direct_costs == D(1)
    assert result.gross_profit == D(2)
    with localcontext(Context(prec=34)):
        expected_margin = D(200) / D(3)
    assert result.gross_margin_pct == expected_margin
    assert round_for_presentation(result.gross_margin_pct) == D("66.67")


def test_rounding_is_explicit_half_up():
    assert round_for_presentation(D("1.005")) == D("1.01")
    assert round_for_presentation(D("-1.005")) == D("-1.01")
    assert round_for_presentation(D("12.345"), places=1) == D("12.3")


@pytest.mark.parametrize("value", [1, 1.25, D("NaN"), D("Infinity")])
def test_presentation_rejects_non_decimal_or_non_finite(value):
    with pytest.raises((TypeError, ValueError)):
        round_for_presentation(value)


@pytest.mark.parametrize("places", [-1, 9, 1.5, True])
def test_presentation_rejects_invalid_precision(places):
    with pytest.raises(ValueError):
        round_for_presentation(D(1), places)


def test_negative_margin():
    result = compute_margin(mk(revenue=D(80000)))
    assert result.gross_profit == D(-60000)
    assert result.gross_margin_pct == D(-75)


def test_missing_is_not_zero():
    result = compute_margin(mk(labour_cost=None))
    assert result.completeness is Completeness.INCOMPLETE
    assert result.missing == ("labour_cost",)
    assert result.gross_margin_pct is None and result.gross_profit is None


def test_multiple_missing_reported_in_stable_component_order():
    result = compute_margin(mk(cloud_cost=None, revenue=None))
    assert result.missing == ("revenue", "cloud_cost")


def test_zero_revenue_margin_undefined():
    result = compute_margin(mk(revenue=D(0)))
    assert result.gross_margin_pct is None
    assert result.gross_profit == D(-140000)


def test_credits_and_refunds_are_negative_cost_lines():
    result = compute_margin(mk(cloud_cost=D(-10), labour_cost=D(20), other_direct_cost=D(-5)))
    assert result.direct_costs == D(5)
    assert result.gross_profit == D(199995)


def test_labour_cost():
    assert compute_labour_cost([(D(10), D(500)), (D("2.5"), D(800))]) == D(7000)
    assert compute_labour_cost([]) == D(0)
    assert compute_labour_cost(None) is None


@pytest.mark.parametrize("entries", [[(D(-1), D(500))], [(D(1), D(-500))]])
def test_labour_rejects_negative_hours_or_rate(entries):
    with pytest.raises(ValueError):
        compute_labour_cost(entries)


@pytest.mark.parametrize("entries", [[(1, D(2))], [(D("NaN"), D(2))], [(D(1), D("Infinity"))]])
def test_labour_rejects_non_decimal_or_non_finite_values(entries):
    with pytest.raises((TypeError, ValueError)):
        compute_labour_cost(entries)


def test_labour_rejects_malformed_entries():
    with pytest.raises(TypeError):
        compute_labour_cost([(D(1),)])  # type: ignore[list-item]


@pytest.mark.parametrize("field,value", [
    ("tenant_id", ""), ("tenant_id", " t1"), ("customer_id", "c1 "),
    ("period", "2026-13"), ("period", "2026-00"), ("period", "26-01"),
    ("currency", "inr"), ("currency", "US"), ("currency", "USDD"),
    ("sources", ["aws"]), ("sources", (" ",)),
])
def test_metadata_validation(field, value):
    with pytest.raises((TypeError, ValueError)):
        compute_margin(mk(**{field: value}))


@pytest.mark.parametrize("field,value", [
    ("revenue", D("-0.01")), ("cloud_cost", D("NaN")),
    ("labour_cost", D("Infinity")), ("other_direct_cost", 10),
    ("revenue", 100),
])
def test_financial_component_validation(field, value):
    with pytest.raises((TypeError, ValueError)):
        compute_margin(mk(**{field: value}))


def test_wrong_input_type_rejected():
    with pytest.raises(TypeError):
        compute_margin(object())  # type: ignore[arg-type]


def test_provenance_carried():
    result = compute_margin(mk())
    assert (result.tenant_id, result.customer_id, result.period, result.currency) == (
        "t1", "c1", "2026-11", "INR"
    )
    assert "aws:cost-explorer" in result.sources


def test_calculation_fingerprint_is_stable_and_changes_with_inputs():
    first = compute_margin(mk())
    same = compute_margin(mk(sources=tuple(reversed(("csv:contracts", "aws:cost-explorer")))))
    changed = compute_margin(mk(cloud_cost=D(50001)))
    assert first.input_fingerprint == same.input_fingerprint
    assert first.input_fingerprint != changed.input_fingerprint
    assert len(first.input_fingerprint) == 64


def test_currency_must_be_in_v1_supported_registry():
    with pytest.raises(ValueError, match="not enabled"):
        compute_margin(mk(currency="JPY"))


def test_arithmetic_uses_fixed_precision_context():
    from decimal import getcontext
    previous = getcontext().prec
    try:
        getcontext().prec = 6
        result = compute_margin(mk(revenue=D(1000000), cloud_cost=D("123456.789123456789"),
                                  labour_cost=D(0), other_direct_cost=D(0)))
        assert result.direct_costs == D("123456.789123456789")
        assert result.gross_profit == D("876543.210876543211")
    finally:
        getcontext().prec = previous
