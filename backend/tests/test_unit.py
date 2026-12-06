"""Unit tests for client validation, accounting, risk metrics, MVO strategy, and compliance rules."""

from decimal import Decimal
import pytest
from pydantic import ValidationError

from backend.src.core.exceptions import InsufficientCashError, InsufficientHoldingsError, InvalidClientProfileError
from backend.src.models.domain import AssetClass, InvestmentObjective, RiskTolerance, TradeAction
from backend.src.models.schemas import ClientCreateRequest
from simulation.market_simulator import MarketSimulator


class TestUnitComponents:
    def test_client_profile_validation_rejects_infeasible_bounds(self, db_session, isolated_env):
        _, orch = isolated_env
        with pytest.raises(ValidationError):
            ClientCreateRequest(
                name="Bad Liquidity",
                risk_tolerance=RiskTolerance.CONSERVATIVE,
                investment_objective=InvestmentObjective.CAPITAL_PRESERVATION,
                investment_horizon_years=5,
                initial_capital=Decimal("50000"),
                liquidity_requirement_pct=Decimal("0.40"),
                max_equity_pct=Decimal("0.30"),
                max_fixed_income_pct=Decimal("0.50"),
                max_alternative_pct=Decimal("0.10"),
                max_cash_pct=Decimal("0.30"),
            )

        # Feasible Pydantic sums, but all risky assets restricted -> infeasible after restrictions
        req = ClientCreateRequest(
            client_id="UNIT-BAD-RESTR",
            name="Restricted Sum Too Low",
            risk_tolerance=RiskTolerance.CONSERVATIVE,
            investment_objective=InvestmentObjective.CAPITAL_PRESERVATION,
            investment_horizon_years=5,
            initial_capital=Decimal("50000"),
            liquidity_requirement_pct=Decimal("0.10"),
            max_equity_pct=Decimal("0.50"),
            max_fixed_income_pct=Decimal("0.50"),
            max_alternative_pct=Decimal("0.20"),
            max_cash_pct=Decimal("0.30"),
            restricted_assets=["EQUITY", "FIXED_INCOME", "ALTERNATIVE"],
        )
        with pytest.raises(InvalidClientProfileError):
            orch.client_agent.register_client(db_session, req)

    def test_portfolio_buy_sell_weighted_average_cost_and_decimal_identity(self, db_session, isolated_env):
        _, orch = isolated_env
        req = ClientCreateRequest(
            client_id="UNIT-ACCT",
            name="Accounting Precision",
            risk_tolerance=RiskTolerance.GROWTH,
            investment_objective=InvestmentObjective.WEALTH_ACCUMULATION,
            investment_horizon_years=15,
            initial_capital=Decimal("1000.00"),
            liquidity_requirement_pct=Decimal("0.00"),
            max_equity_pct=Decimal("1.00"),
            max_fixed_income_pct=Decimal("1.00"),
            max_alternative_pct=Decimal("1.00"),
            max_cash_pct=Decimal("1.00"),
            max_volatility_ceiling=Decimal("0.40"),
        )
        orch.client_agent.register_client(db_session, req)

        # Buy 4 units at 100.00 -> notional=400.00, cost=0.40, cash=599.60
        orch.portfolio_engine.apply_buy(db_session, "UNIT-ACCT", AssetClass.EQUITY, Decimal("4"), Decimal("100.0000"))
        # Buy 6 units at 120.00 -> notional=720.00? Wait: cash=599.60, so buy 2 units at 120.00 -> notional=240.00, cost=0.24
        orch.portfolio_engine.apply_buy(db_session, "UNIT-ACCT", AssetClass.EQUITY, Decimal("2"), Decimal("120.0000"))
        db_session.commit()

        # Total qty = 6, cost basis = 400 + 240 = 640 -> avg cost = 106.6667
        prices = {
            AssetClass.EQUITY: Decimal("130.0000"),
            AssetClass.FIXED_INCOME: Decimal("100.0000"),
            AssetClass.CASH: Decimal("100.0000"),
            AssetClass.ALTERNATIVE: Decimal("100.0000"),
        }
        snap = orch.portfolio_engine.build_snapshot(db_session, "UNIT-ACCT", prices)
        assert snap.holdings[AssetClass.EQUITY].quantity == Decimal("6.000000")
        assert snap.holdings[AssetClass.EQUITY].average_cost == Decimal("106.6667")
        assert snap.cash_balance == Decimal("359.36")

        # Sell 3 units at 130.00 -> notional=390.00, cost=0.39, net_proceeds=389.61
        orch.portfolio_engine.apply_sell(db_session, "UNIT-ACCT", AssetClass.EQUITY, Decimal("3"), Decimal("130.0000"))
        db_session.commit()

        snap2 = orch.portfolio_engine.build_snapshot(db_session, "UNIT-ACCT", prices)
        portfolio = orch.portfolio_engine.get_portfolio_orm(db_session, "UNIT-ACCT")
        assert snap2.holdings[AssetClass.EQUITY].quantity == Decimal("3.000000")
        assert snap2.cash_balance == Decimal("748.97")
        # Exact accounting reconciliation: total_value - initial_capital == realized + unrealized - tx_costs
        net_equity_gain = snap2.total_value - Decimal("1000.00")
        pnl_sum = snap2.realized_pnl + snap2.unrealized_pnl - portfolio.total_transaction_costs
        assert abs(net_equity_gain - pnl_sum) <= Decimal("0.01")

    def test_portfolio_engine_insufficient_guards(self, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)
        with pytest.raises(InsufficientCashError):
            orch.portfolio_engine.apply_buy(db_session, "CLI-001", AssetClass.EQUITY, Decimal("999999"), Decimal("100"))
        with pytest.raises(InsufficientHoldingsError):
            orch.portfolio_engine.apply_sell(db_session, "CLI-001", AssetClass.EQUITY, Decimal("1"), Decimal("100"))

    def test_mvo_strategy_respects_policy_constraints(self, db_session, isolated_env):
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=50)
        sim = MarketSimulator(seed=42, months=24).generate()
        shock_snap = next(m for m in sim if m.regime.value == "SHOCK")

        for c in clients:
            snap = orch.portfolio_engine.build_snapshot(db_session, c.client_id, shock_snap.prices)
            targets = orch.strategy_agent.compute_target_weights(c, snap.allocations, shock_snap)
            assert abs(sum(targets.values()) - Decimal("1.0000")) <= Decimal("0.0002")
            assert targets[AssetClass.CASH] >= c.liquidity_requirement_pct
            assert targets[AssetClass.EQUITY] <= c.max_equity_pct
            assert targets[AssetClass.FIXED_INCOME] <= c.max_fixed_income_pct
            assert targets[AssetClass.ALTERNATIVE] <= c.max_alternative_pct
            for r in c.restricted_assets:
                assert targets[AssetClass(r)] == Decimal("0.0000")

    def test_risk_agent_var_and_volatility(self, db_session, isolated_env):
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=2)
        market = orch.get_current_market()
        snap = orch.portfolio_engine.build_snapshot(db_session, clients[0].client_id, market.prices)
        risk = orch.risk_agent.evaluate_portfolio(clients[0], snap, market)
        assert risk.portfolio_volatility >= 0.0
        assert 0.0 <= risk.herfindahl_concentration <= 1.0
        assert risk.var_99_monthly >= risk.var_95_monthly
