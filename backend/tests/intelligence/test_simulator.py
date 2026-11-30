from decimal import Decimal as D

import pytest

from marginguard.intelligence.simulator import MarginRecoverySimulator, RecoveryScenario


def test_simulator_calculates_recovery_deterministically():
    result=MarginRecoverySimulator().simulate(currency="INR",revenue="100000",cloud_cost="30000",
        labour_cost="20000",other_direct_cost="5000",
        scenario=RecoveryScenario(cloud_cost_reduction_pct=D(20),labour_hours_reduction_pct=D(10),
            contract_repricing=D(5000),service_tier_revenue_delta=D(2000)))
    assert result.baseline_gross_profit=="45000"
    assert result.scenario_revenue=="107000"
    assert result.scenario_direct_costs=="42000.0"
    assert result.scenario_gross_profit=="65000.0"
    assert result.gross_profit_delta=="20000.0"
    assert result.input_fingerprint==MarginRecoverySimulator().simulate(currency="INR",revenue="100000",
        cloud_cost="30000",labour_cost="20000",other_direct_cost="5000",
        scenario=RecoveryScenario(cloud_cost_reduction_pct=D("20"),labour_hours_reduction_pct=D("10"),
            contract_repricing=D("5000"),service_tier_revenue_delta=D("2000"))).input_fingerprint


@pytest.mark.parametrize("pct",[-1,101])
def test_simulator_rejects_percentages_outside_bounds(pct):
    with pytest.raises(ValueError):
        MarginRecoverySimulator().simulate(currency="INR",revenue="100",cloud_cost="10",
            labour_cost="10",other_direct_cost="0",scenario=RecoveryScenario(cloud_cost_reduction_pct=D(pct)))


def test_simulator_rejects_negative_resulting_cost_or_revenue():
    with pytest.raises(ValueError):
        MarginRecoverySimulator().simulate(currency="INR",revenue="100",cloud_cost="10",
            labour_cost="10",other_direct_cost="0",scenario=RecoveryScenario(contract_repricing=D(-200)))


def test_simulator_preserves_cost_credits_and_rejects_percent_savings_on_net_credit():
    result=MarginRecoverySimulator().simulate(currency="INR",revenue="100",cloud_cost="-20",
        labour_cost="10",other_direct_cost="-5",scenario=RecoveryScenario())
    assert result.baseline_direct_costs=="-15"
    assert result.baseline_gross_profit=="115"
    with pytest.raises(ValueError,match="credits"):
        MarginRecoverySimulator().simulate(currency="INR",revenue="100",cloud_cost="-20",
            labour_cost="10",other_direct_cost="-5",
            scenario=RecoveryScenario(cloud_cost_reduction_pct=D(10)))
