from decimal import Decimal as D

import pytest

from marginguard.financial import (
    CALC_VERSION,
    Completeness,
    MarginInput,
    compute_labour_cost,
    compute_margin,
)


def mk(**kw):
    base = {
        "tenant_id": "t1", "customer_id": "c1", "period": "2026-11", "currency": "INR",
        "revenue": D(200000), "cloud_cost": D(50000), "labour_cost": D(80000),
        "other_direct_cost": D(10000), "sources": ("csv:contracts", "aws:cost-explorer"),
    }
    base.update(kw)
    return MarginInput(**base)


def test_basic_margin():
    r = compute_margin(mk())
    assert r.direct_costs == D("140000.00")
    assert r.gross_profit == D("60000.00")
    assert r.gross_margin_pct == D("30.00")
    assert r.completeness is Completeness.COMPLETE
    assert r.calc_version == CALC_VERSION


def test_negative_margin():
    r = compute_margin(mk(revenue=D(80000)))
    assert r.gross_profit == D("-60000.00")
    assert r.gross_margin_pct == D("-75.00")


def test_missing_is_not_zero():
    r = compute_margin(mk(labour_cost=None))
    assert r.completeness is Completeness.INCOMPLETE
    assert r.missing == ("labour_cost",)
    assert r.gross_margin_pct is None and r.gross_profit is None


def test_multiple_missing_reported():
    r = compute_margin(mk(cloud_cost=None, revenue=None))
    assert set(r.missing) == {"revenue", "cloud_cost"}


def test_zero_revenue_margin_undefined():
    r = compute_margin(mk(revenue=D(0)))
    assert r.gross_margin_pct is None
    assert r.gross_profit == D("-140000.00")


def test_rounding_half_up():
    r = compute_margin(mk(revenue=D(3), cloud_cost=D(1), labour_cost=D(0), other_direct_cost=D(0)))
    assert r.gross_margin_pct == D("66.67")


def test_labour_cost():
    assert compute_labour_cost([(D(10), D(500)), (D("2.5"), D(800))]) == D(7000)
    assert compute_labour_cost([]) == D(0)
    assert compute_labour_cost(None) is None


def test_labour_rejects_negative():
    with pytest.raises(ValueError):
        compute_labour_cost([(D(-1), D(500))])


def test_negative_revenue_rejected():
    with pytest.raises(ValueError):
        compute_margin(mk(revenue=D(-5)))


def test_provenance_carried():
    r = compute_margin(mk())
    assert (r.tenant_id, r.customer_id, r.period, r.currency) == ("t1", "c1", "2026-11", "INR")
    assert "aws:cost-explorer" in r.sources
