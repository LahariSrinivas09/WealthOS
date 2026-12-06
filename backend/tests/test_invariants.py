"""Tests proving all 10 Critical System Invariants (PRD Section 11) against actual portfolio state."""

import numpy as np
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
import threading
import pytest

from backend.src.core.decimal_utils import ZERO, q_money, q_pct, q_price, q_qty
from backend.src.core.exceptions import (
    AccountIsolationError,
    ComplianceBypassAttemptError,
    ComplianceRejectionError,
    DuplicateTransactionError,
)
from backend.src.database import session as db_session_mod
from backend.src.database.orm import (
    AuditLogORM,
    CashYieldAccrualORM,
    ComplianceDecisionORM,
    PortfolioORM,
    TransactionORM,
)
from backend.src.database.session import get_session_factory
from backend.src.models.domain import AssetClass, ComplianceStatus, MarketRegime, TradeAction
from backend.src.models.schemas import ClientCreateRequest
from backend.src.models.domain import InvestmentObjective, RiskTolerance
from simulation.market_simulator import MarketSimulator


def _make_client_req(
    client_id: str,
    capital: str = "100000.00",
    max_eq: str = "0.6000",
    max_fi: str = "0.8000",
    max_alt: str = "0.2000",
    max_cash: str = "1.0000",
    liq: str = "0.1000",
    max_vol: str = "0.1800",
    restricted: list[str] | None = None,
) -> ClientCreateRequest:
    return ClientCreateRequest(
        client_id=client_id,
        name=f"Invariant Test {client_id}",
        risk_tolerance=RiskTolerance.BALANCED,
        investment_objective=InvestmentObjective.BALANCED_GROWTH,
        investment_horizon_years=10,
        initial_capital=Decimal(capital),
        liquidity_requirement_pct=Decimal(liq),
        max_equity_pct=Decimal(max_eq),
        max_fixed_income_pct=Decimal(max_fi),
        max_alternative_pct=Decimal(max_alt),
        max_cash_pct=Decimal(max_cash),
        max_volatility_ceiling=Decimal(max_vol),
        max_drawdown_limit=Decimal("0.2500"),
        restricted_assets=restricted or [],
    )


class TestCriticalSystemInvariants:
    """Explicit verification of Invariants 1 through 10."""

    def test_invariant_1_compliance_enforcement(self, db_session, isolated_env):
        """INVARIANT 1: No transaction can execute without passing mandatory compliance validation."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-1", restricted=["ALTERNATIVE"]))
        market = orch.get_current_market()

        # Attempt restricted BUY via ExecutionAgent directly -> must be blocked by ComplianceAgent
        with pytest.raises(ComplianceRejectionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV1-RESTRICTED",
                client_id="INV-1",
                action=TradeAction.BUY,
                asset_class=AssetClass.ALTERNATIVE,
                quantity=Decimal("10"),
                market=market,
            )

        # Attempt forged decision ID bypass -> must raise ComplianceBypassAttemptError
        with pytest.raises(ComplianceBypassAttemptError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV1-BYPASS",
                client_id="INV-1",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("10"),
                market=market,
                expected_decision_id="CMP-FORGED-ID",
            )

        # Verify zero transactions executed and cash untouched
        assert db_session.query(TransactionORM).filter(TransactionORM.client_id == "INV-1").count() == 0
        portfolio = orch.portfolio_engine.get_portfolio_orm(db_session, "INV-1")
        assert portfolio.cash_balance == Decimal("100000.00")

    def test_invariant_1b_consumed_approval_cannot_be_reused_via_expected_decision_id(self, db_session, isolated_env):
        """INVARIANT 1B: An already-consumed compliance approval cannot be reused via expected_decision_id."""
        _, orch = isolated_env
        orch.client_agent.register_client(
            db_session,
            _make_client_req("INV-1B", capital="100000.00", max_eq="0.8000", max_vol="0.3000"),
        )
        market = orch.get_current_market()

        # Pre-validate proposal to obtain an APPROVED decision_id
        pre_decision = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="TX-INV1B-1",
            client_id="INV-1B",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("50"),
            market=market,
            persist=True,
        )
        db_session.commit()
        assert pre_decision.status == ComplianceStatus.APPROVED

        # Execute the approved trade once using expected_decision_id
        tx = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV1B-1",
            client_id="INV-1B",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("50"),
            market=market,
            expected_decision_id=pre_decision.decision_id,
        )
        assert tx.status == "EXECUTED"

        # Both the pre-validated decision and execution decision must be marked consumed
        db_session.expire_all()
        pre_row = (
            db_session.query(ComplianceDecisionORM)
            .filter(ComplianceDecisionORM.decision_id == pre_decision.decision_id)
            .first()
        )
        exec_row = (
            db_session.query(ComplianceDecisionORM)
            .filter(ComplianceDecisionORM.decision_id == tx.compliance_decision_id)
            .first()
        )
        assert pre_row is not None and pre_row.consumed is True
        assert exec_row is not None and exec_row.consumed is True

        # Reusing the consumed expected_decision_id for a NEW transaction must fail
        with pytest.raises(ComplianceBypassAttemptError, match="already been consumed"):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV1B-REUSE-NEW",
                client_id="INV-1B",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("50"),
                market=market,
                expected_decision_id=pre_decision.decision_id,
            )

        # Exact idempotent retry of the original TX-INV1B-1 with its consumed decision_id returns existing tx
        retry_tx = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV1B-1",
            client_id="INV-1B",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("50"),
            market=market,
            expected_decision_id=pre_decision.decision_id,
        )
        assert retry_tx.tx_id == tx.tx_id

        # Also verify the execution decision itself cannot be reused
        with pytest.raises(ComplianceBypassAttemptError, match="already been consumed"):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV1B-REUSE-EXEC",
                client_id="INV-1B",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("50"),
                market=market,
                expected_decision_id=tx.compliance_decision_id,
            )

        assert db_session.query(TransactionORM).filter(TransactionORM.client_id == "INV-1B").count() == 1
        snap = orch.portfolio_engine.build_snapshot(db_session, "INV-1B", market.prices)
        assert snap.holdings[AssetClass.EQUITY].quantity == Decimal("50.000000")

    def test_invariant_2_account_isolation(self, db_session, isolated_env):
        """INVARIANT 2: A transaction belonging to one client must never affect another client's holdings or balance."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-2A", capital="100000.00"))
        orch.client_agent.register_client(db_session, _make_client_req("INV-2B", capital="250000.00"))
        market = orch.get_current_market()

        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV2-A1",
            client_id="INV-2A",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("100"),
            market=market,
        )

        # Reusing INV-2A's tx_id for INV-2B must raise AccountIsolationError
        with pytest.raises(AccountIsolationError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV2-A1",
                client_id="INV-2B",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("100"),
                market=market,
            )

        snap_b = orch.portfolio_engine.build_snapshot(db_session, "INV-2B", market.prices)
        assert snap_b.cash_balance == Decimal("250000.00")
        assert snap_b.holdings[AssetClass.EQUITY].quantity == Decimal("0.000000")

    def test_invariant_3_cash_conservation(self, db_session, isolated_env):
        """INVARIANT 3: A client cannot spend more cash than is available."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-3", capital="10000.00", max_eq="1.0000", liq="0.0000", max_vol="0.5000"))
        market = orch.get_current_market()
        price = market.prices[AssetClass.EQUITY]
        excessive_qty = (Decimal("10500.00") / price)

        with pytest.raises(ComplianceRejectionError) as exc:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV3-OVER",
                client_id="INV-3",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=excessive_qty,
                market=market,
            )
        assert exc.value.details["violation_category"] == "INSUFFICIENT_CASH"
        assert orch.portfolio_engine.get_portfolio_orm(db_session, "INV-3").cash_balance == Decimal("10000.00")

    def test_invariant_4_holdings_conservation(self, db_session, isolated_env):
        """INVARIANT 4: A client cannot sell more assets than they own."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-4", capital="100000.00"))
        market = orch.get_current_market()

        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV4-BUY",
            client_id="INV-4",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("50"),
            market=market,
        )

        with pytest.raises(ComplianceRejectionError) as exc:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV4-SELL",
                client_id="INV-4",
                action=TradeAction.SELL,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("51"),
                market=market,
            )
        assert exc.value.details["violation_category"] == "INSUFFICIENT_HOLDINGS"
        snap = orch.portfolio_engine.build_snapshot(db_session, "INV-4", market.prices)
        assert snap.holdings[AssetClass.FIXED_INCOME].quantity == Decimal("50.000000")

    def test_invariant_5_allocation_constraints(self, db_session, isolated_env):
        """INVARIANT 5: No executed transaction may cause a portfolio to violate hard allocation limits."""
        _, orch = isolated_env
        orch.client_agent.register_client(
            db_session,
            _make_client_req("INV-5", capital="100000.00", max_eq="0.3000", liq="0.1000", max_vol="0.3000"),
        )
        market = orch.get_current_market()
        # 400 shares * $100 = $40,000 (40% > 30% max_equity_pct)
        with pytest.raises(ComplianceRejectionError) as exc:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5-ALLOC",
                client_id="INV-5",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("400"),
                market=market,
            )
        assert exc.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

    def test_invariant_5b_sell_allocation_max_cash_and_denominator_limits(self, db_session, isolated_env):
        """INVARIANT 5B: SELL trades must not breach max_cash_pct or push non-sold assets above allocation caps."""
        _, orch = isolated_env
        market = orch.get_current_market()

        # Case A: Mandate with max_cash_pct = 0.3000 (fully invested institutional mandate)
        orch.client_agent.register_client(
            db_session,
            _make_client_req(
                "INV-5B-CASH",
                capital="100000.00",
                max_eq="0.3500",
                max_fi="0.9000",
                max_alt="0.1000",
                max_cash="0.3000",
                liq="0.0500",
                max_vol="0.2500",
            ),
        )
        # Buy 750 FI ($75,000 -> 75% FI, ~25% CASH <= 30% max_cash_pct)
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5B-BUY-FI",
            client_id="INV-5B-CASH",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("750"),
            market=market,
        )
        snap_before = orch.portfolio_engine.build_snapshot(db_session, "INV-5B-CASH", market.prices)

        # Selling 200 FI ($20,000) raises CASH from ~25% to ~45% > 30% max_cash_pct -> REJECTED
        with pytest.raises(ComplianceRejectionError) as exc_cash:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5B-SELL-OVER-CASH",
                client_id="INV-5B-CASH",
                action=TradeAction.SELL,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("200"),
                market=market,
            )
        assert exc_cash.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"
        snap_after = orch.portfolio_engine.build_snapshot(db_session, "INV-5B-CASH", market.prices)
        assert snap_after.cash_balance == snap_before.cash_balance
        assert snap_after.holdings[AssetClass.FIXED_INCOME].quantity == Decimal("750.000000")

        # Case B: SELL fee shrinks portfolio total, pushing non-sold EQUITY at boundary above max_equity_pct
        orch.client_agent.register_client(
            db_session,
            _make_client_req(
                "INV-5B-DENOM",
                capital="100000.00",
                max_eq="0.3500",
                max_fi="0.7000",
                max_cash="1.0000",
                liq="0.0500",
                max_vol="0.2500",
            ),
        )
        # Buy 550 FI ($55,000, fee $55.00 -> total $99,945.00), then 349.6 EQ ($34,960, fee $34.96 -> total $99,910.04, EQ weight 34.99%)
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5B-DENOM-FI",
            client_id="INV-5B-DENOM",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("550"),
            market=market,
        )
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5B-DENOM-EQ",
            client_id="INV-5B-DENOM",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("349.6"),
            market=market,
        )
        # Selling 550 FI ($55,000, fee=$55.00) shrinks total to $99,855.04 -> EQ = 34960/99855.04 = 0.3501 > 0.3500
        with pytest.raises(ComplianceRejectionError) as exc_denom:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5B-DENOM-SELL-FI",
                client_id="INV-5B-DENOM",
                action=TradeAction.SELL,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("550"),
                market=market,
            )
        assert exc_denom.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

    def test_invariant_5c_sell_allows_limit_restoring_trim_and_blocks_volatility_spike(self, db_session, isolated_env):
        """INVARIANT 5C: SELL trims of drifted overweight holdings are allowed, but SELLs that spike vol above ceiling are blocked."""
        _, orch = isolated_env
        timeline = MarketSimulator(seed=42, months=24).generate()
        shock_market = deepcopy(next(m for m in timeline if m.regime == MarketRegime.SHOCK))
        shock_market.prices = {
            AssetClass.EQUITY: Decimal("100.0000"),
            AssetClass.FIXED_INCOME: Decimal("100.0000"),
            AssetClass.CASH: Decimal("100.0000"),
            AssetClass.ALTERNATIVE: Decimal("100.0000"),
        }

        # Client with tight volatility ceiling 14.00%:
        # Under SHOCK (corr(EQ, FI) = -0.35), 40% EQ + 50% FI + 10% CASH has vol ~13.49% <= 14.00%
        # Selling all FI leaves 40% EQ + 60% CASH -> loses negative-corr hedge -> vol rises to ~14.40% > 14.00%
        orch.client_agent.register_client(
            db_session,
            _make_client_req(
                "INV-5C-VOL",
                capital="100000.00",
                max_eq="0.5000",
                max_fi="0.6000",
                max_cash="1.0000",
                liq="0.0500",
                max_vol="0.1400",
            ),
        )
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5C-FI",
            client_id="INV-5C-VOL",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("500"),
            market=shock_market,
        )
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5C-EQ",
            client_id="INV-5C-VOL",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("400"),
            market=shock_market,
        )

        # Selling the diversifying FI hedge spikes volatility above 14.00% -> REJECTED
        with pytest.raises(ComplianceRejectionError) as exc_vol:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5C-SELL-HEDGE",
                client_id="INV-5C-VOL",
                action=TradeAction.SELL,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("500"),
                market=shock_market,
            )
        assert exc_vol.value.details["violation_category"] == "RISK_CEILING_BREACH"

        # Now simulate EQUITY price appreciation from $100 -> $180 (pushing EQUITY weight ~54.58% > 50.00% limit)
        rallied_market = deepcopy(shock_market)
        rallied_market.prices[AssetClass.EQUITY] = Decimal("180.0000")

        # Attempting to BUY while already overweight must be REJECTED
        with pytest.raises(ComplianceRejectionError) as exc_buy_over:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5C-BUY-OVER",
                client_id="INV-5C-VOL",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("10"),
                market=rallied_market,
            )
        assert exc_buy_over.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

        # Partial trim of 10 EQUITY reduces weight (~54.58% -> ~53.22%): STILL above 50%, yet strictly reducing -> ALLOWED
        trim_tx = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5C-TRIM-EQ",
            client_id="INV-5C-VOL",
            action=TradeAction.SELL,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("10"),
            market=rallied_market,
        )
        assert trim_tx.status == "EXECUTED"
        post_trim_snap = orch.portfolio_engine.build_snapshot(db_session, "INV-5C-VOL", rallied_market.prices)
        assert post_trim_snap.allocations[AssetClass.EQUITY] > Decimal("0.5000")
        assert post_trim_snap.holdings[AssetClass.EQUITY].quantity == Decimal("390.000000")

    def test_invariant_5d_rule6_fee_worsening_tolerance_and_unchanged_violation(self, db_session, isolated_env):
        """INVARIANT 5D: Rule 6 blocks unrelated BUY/SELL fees that worsen existing violations > 1bp tolerance, while allowing trims, unchanged, and <=1bp rounding."""
        _, orch = isolated_env
        base_market = orch.get_current_market()

        client = orch.client_agent.register_client(
            db_session,
            _make_client_req(
                "INV-5D",
                capital="200000.00",
                max_eq="0.8000",
                max_fi="0.8000",
                max_alt="0.2500",
                max_cash="1.0000",
                liq="0.0500",
                max_vol="0.3500",
            ),
        )

        # 1. Genuinely unsuitable BUY creating a new violation (> 25% ALTERNATIVE) is rejected
        with pytest.raises(ComplianceRejectionError) as exc_unsuitable:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5D-UNSUIT",
                client_id="INV-5D",
                action=TradeAction.BUY,
                asset_class=AssetClass.ALTERNATIVE,
                quantity=Decimal("600"),
                market=base_market,
            )
        assert exc_unsuitable.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

        # Seed compliant holdings: 200 FIXED_INCOME ($20,000) + 498 ALTERNATIVE ($49,800 <= 25%)
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5D-FI",
            client_id="INV-5D",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("200"),
            market=base_market,
        )
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5D-ALT",
            client_id="INV-5D",
            action=TradeAction.BUY,
            asset_class=AssetClass.ALTERNATIVE,
            quantity=Decimal("498"),
            market=base_market,
        )

        # Rally ALTERNATIVE $100 -> $300 so ALTERNATIVE passively exceeds 25% (~49.88%)
        rally_market = deepcopy(base_market)
        rally_market.prices[AssetClass.ALTERNATIVE] = Decimal("300.0000")
        snap_rally = orch.portfolio_engine.build_snapshot(db_session, "INV-5D", rally_market.prices)
        pre_alt_w = snap_rally.allocations[AssetClass.ALTERNATIVE]
        assert pre_alt_w > client.max_alternative_pct

        # 2. Unrelated BUY 1100 FIXED_INCOME ($110,000, fee $110 -> ALT increases > 0.0001) -> REJECTED
        fi_px = q_price(rally_market.prices[AssetClass.FIXED_INCOME])
        buy_notional = q_money(Decimal("1100") * fi_px)
        buy_fee = q_money((buy_notional * Decimal(orch.bps)) / Decimal("10000"))
        post_buy_alt_w = q_pct(snap_rally.holdings[AssetClass.ALTERNATIVE].market_value / q_money(snap_rally.total_value - buy_fee))
        assert post_buy_alt_w - pre_alt_w > Decimal("0.0001")

        with pytest.raises(ComplianceRejectionError) as exc_unrel_buy:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5D-UNREL-BUY",
                client_id="INV-5D",
                action=TradeAction.BUY,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("1100"),
                market=rally_market,
            )
        assert exc_unrel_buy.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

        # Buy 900 EQUITY in two smaller legs or wait: buy 50 EQUITY first ($5k, fee $5 -> rounding tolerance <= 0.0001)
        # First verify rounding tolerance on small unrelated BUY 150 EQUITY ($15,000, fee $15 -> delta <= 0.0001)
        eq_px = q_price(rally_market.prices[AssetClass.EQUITY])
        small_buy_fee = q_money((q_money(Decimal("150") * eq_px) * Decimal(orch.bps)) / Decimal("10000"))
        tol_alt_w = q_pct(snap_rally.holdings[AssetClass.ALTERNATIVE].market_value / q_money(snap_rally.total_value - small_buy_fee))
        assert Decimal("0.0000") <= tol_alt_w - pre_alt_w <= Decimal("0.0001")

        # 3. Rounding tolerance check (<= 0.0001 increase due to small unrelated BUY fee) -> APPROVED
        dec_tol = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="TX-INV5D-TOL",
            client_id="INV-5D",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("150"),
            market=rally_market,
            persist=False,
        )
        assert dec_tol.status == ComplianceStatus.APPROVED

        # Acquire 900 EQUITY in 3 tranches of 300 ($30k each, fee $30 -> each <= 0.0001), then test large SELL 900 EQUITY
        for leg in range(3):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id=f"TX-INV5D-EQ-LEG-{leg}",
                client_id="INV-5D",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("300"),
                market=rally_market,
            )

        snap_pre_sell = orch.portfolio_engine.build_snapshot(db_session, "INV-5D", rally_market.prices)
        pre_sell_alt_w = snap_pre_sell.allocations[AssetClass.ALTERNATIVE]
        sell_notional = q_money(Decimal("900") * eq_px)
        sell_fee = q_money((sell_notional * Decimal(orch.bps)) / Decimal("10000"))
        post_sell_alt_w = q_pct(snap_pre_sell.holdings[AssetClass.ALTERNATIVE].market_value / q_money(snap_pre_sell.total_value - sell_fee))
        assert post_sell_alt_w - pre_sell_alt_w > Decimal("0.0001")

        # 4. Unrelated SELL whose fee worsens existing ALTERNATIVE violation > 1bp tolerance -> REJECTED
        with pytest.raises(ComplianceRejectionError) as exc_unrel_sell:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV5D-UNREL-SELL",
                client_id="INV-5D",
                action=TradeAction.SELL,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("900"),
                market=rally_market,
            )
        assert exc_unrel_sell.value.details["violation_category"] == "ALLOCATION_LIMIT_EXCEEDED"

        # 5. Trade leaving existing violation unchanged (SELL 10 EQ: fee $1 -> ALT stays at pre_sell_alt_w) -> APPROVED & EXECUTED
        tiny_sell_fee = q_money((q_money(Decimal("10") * eq_px) * Decimal(orch.bps)) / Decimal("10000"))
        unchanged_alt_w = q_pct(snap_pre_sell.holdings[AssetClass.ALTERNATIVE].market_value / q_money(snap_pre_sell.total_value - tiny_sell_fee))
        assert unchanged_alt_w == pre_sell_alt_w

        tx_unchanged = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5D-UNCHANGED",
            client_id="INV-5D",
            action=TradeAction.SELL,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("10"),
            market=rally_market,
        )
        assert tx_unchanged.status == "EXECUTED"

        # 6. SELL that reduces existing ALTERNATIVE violation (still > 25% after partial trim) -> APPROVED & EXECUTED
        tx_reduce = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV5D-REDUCE-ALT",
            client_id="INV-5D",
            action=TradeAction.SELL,
            asset_class=AssetClass.ALTERNATIVE,
            quantity=Decimal("20"),
            market=rally_market,
        )
        assert tx_reduce.status == "EXECUTED"
        snap_final = orch.portfolio_engine.build_snapshot(db_session, "INV-5D", rally_market.prices)
        assert client.max_alternative_pct < snap_final.allocations[AssetClass.ALTERNATIVE] < pre_sell_alt_w

        # 7. Strategy agent orders policy-cap trim ahead of other rebalances on passively drifted portfolio
        _, proposals = orch.strategy_agent.generate_rebalance_trades(
            client=client,
            snapshot=snap_final,
            market=rally_market,
            simulation_id="SIM-5D",
            month_index=1,
        )
        assert len(proposals) >= 1
        assert proposals[0].action == TradeAction.SELL
        assert proposals[0].asset_class == AssetClass.ALTERNATIVE

    def test_invariant_6_atomicity(self, db_session, isolated_env):
        """INVARIANT 6: A failed transaction must not produce partial portfolio updates."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-6", capital="100000.00"))
        market = orch.get_current_market()

        with pytest.raises(RuntimeError, match="Simulated execution failure"):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV6-FAIL",
                client_id="INV-6",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("100"),
                market=market,
                inject_failure_after_debit=True,
            )

        # Portfolio cash, holdings, and transactions must be completely unchanged
        snap = orch.portfolio_engine.build_snapshot(db_session, "INV-6", market.prices)
        assert snap.cash_balance == Decimal("100000.00")
        assert snap.holdings[AssetClass.EQUITY].quantity == Decimal("0.000000")
        assert db_session.query(TransactionORM).filter(TransactionORM.tx_id == "TX-INV6-FAIL").count() == 0

    def test_invariant_7_idempotency(self, db_session, isolated_env):
        """INVARIANT 7: Submitting the same tx_id multiple times must not result in multiple executions."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-7", capital="100000.00"))
        market = orch.get_current_market()

        tx1 = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV7-IDEM",
            client_id="INV-7",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("100"),
            market=market,
        )
        cash_after_first = orch.portfolio_engine.get_portfolio_orm(db_session, "INV-7").cash_balance

        # Exact retry WITHOUT expected_decision_id
        tx2 = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV7-IDEM",
            client_id="INV-7",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("100"),
            market=market,
        )
        assert tx1.tx_id == tx2.tx_id

        # Exact retry WITH the original consumed approval ID must also succeed idempotently
        tx3 = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV7-IDEM",
            client_id="INV-7",
            action=TradeAction.BUY,
            asset_class=AssetClass.EQUITY,
            quantity=Decimal("100"),
            market=market,
            expected_decision_id=tx1.compliance_decision_id,
        )
        assert tx3.tx_id == tx1.tx_id
        assert orch.portfolio_engine.get_portfolio_orm(db_session, "INV-7").cash_balance == cash_after_first
        assert orch.portfolio_engine.build_snapshot(db_session, "INV-7", market.prices).holdings[AssetClass.EQUITY].quantity == Decimal("100.000000")
        assert db_session.query(TransactionORM).filter(TransactionORM.tx_id == "TX-INV7-IDEM").count() == 1

        # Reusing same tx_id with modified quantity must raise DuplicateTransactionError
        with pytest.raises(DuplicateTransactionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV7-IDEM",
                client_id="INV-7",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("150"),
                market=market,
            )

        # Reusing same tx_id with modified asset class must raise DuplicateTransactionError
        with pytest.raises(DuplicateTransactionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV7-IDEM",
                client_id="INV-7",
                action=TradeAction.BUY,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("100"),
                market=market,
            )

    def test_invariant_8_auditability(self, db_session, isolated_env):
        """INVARIANT 8: Every proposed transaction must have a recorded decision and explanation."""
        _, orch = isolated_env
        orch.client_agent.register_client(db_session, _make_client_req("INV-8", capital="100000.00", restricted=["ALTERNATIVE"]))
        market = orch.get_current_market()

        # Approved trade
        orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="TX-INV8-OK",
            client_id="INV-8",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("100"),
            market=market,
        )
        # Rejected trade
        with pytest.raises(ComplianceRejectionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="TX-INV8-BAD",
                client_id="INV-8",
                action=TradeAction.BUY,
                asset_class=AssetClass.ALTERNATIVE,
                quantity=Decimal("10"),
                market=market,
            )

        dec_ok = db_session.query(ComplianceDecisionORM).filter(ComplianceDecisionORM.tx_id == "TX-INV8-OK").first()
        dec_bad = db_session.query(ComplianceDecisionORM).filter(ComplianceDecisionORM.tx_id == "TX-INV8-BAD").first()
        assert dec_ok is not None and dec_ok.status == ComplianceStatus.APPROVED.value and len(dec_ok.explanation) > 0
        assert dec_bad is not None and dec_bad.status == ComplianceStatus.REJECTED.value and len(dec_bad.explanation) > 0
        assert db_session.query(AuditLogORM).filter(AuditLogORM.tx_id == "TX-INV8-BAD").count() >= 1

    def test_invariant_9_determinism(self, db_session, isolated_env):
        """INVARIANT 9: Same simulation seed and configuration must produce reproducible results."""
        _, orch = isolated_env
        sim1 = orch.run_simulation(db_session, seed=77, months=6, client_count=10, reset_portfolios=True)
        sim2 = orch.run_simulation(db_session, seed=77, months=6, client_count=10, reset_portfolios=True)

        assert sim1.initial_aum == sim2.initial_aum
        assert sim1.final_aum == sim2.final_aum
        assert sim1.aggregate_return_pct == sim2.aggregate_return_pct
        assert sim1.total_trades_executed == sim2.total_trades_executed
        assert sim1.total_transaction_costs == sim2.total_transaction_costs
        assert sim1.monthly_summary == sim2.monthly_summary

    def test_invariant_10_concurrency_safety(self, db_session, isolated_env):
        """INVARIANT 10: Concurrent same-account workers without external locks must preserve derived bounds and zero duplicates."""
        _, orch = isolated_env
        client_req = _make_client_req(
            "INV-10",
            capital="100000.00",
            max_eq="0.9000",
            liq="0.0500",
            max_vol="0.4000",
        )
        client = orch.client_agent.register_client(db_session, client_req)
        market = orch.get_current_market()
        factory = get_session_factory()

        unit_price = q_price(market.prices[AssetClass.EQUITY])
        qty_per_trade = q_qty(Decimal("100"))
        notional_per_trade = q_money(qty_per_trade * unit_price)
        fee_per_trade = q_money((notional_per_trade * Decimal(orch.bps)) / Decimal("10000"))
        total_debit_per_trade = q_money(notional_per_trade + fee_per_trade)

        # Independent covariance volatility calculator (does not call RiskManagementAgent)
        cov4 = np.zeros((4, 4), dtype=float)
        cov4[:3, :3] = np.array(market.covariance_matrix, dtype=float)
        cov4[3, 3] = float(market.annualized_volatility[AssetClass.CASH]) ** 2

        # Derive exact maximum executable trades independently from prices, fees, capital, and policy limits
        expected_max_trades = 0
        sim_cash = q_money(client.initial_capital)
        sim_eq_mv = ZERO
        for k in range(1, 13):
            if sim_cash < total_debit_per_trade:
                break
            next_cash = q_money(sim_cash - total_debit_per_trade)
            next_eq_mv = q_money(sim_eq_mv + notional_per_trade)
            next_total = q_money(next_cash + next_eq_mv)
            next_eq_w = q_pct(next_eq_mv / next_total)
            next_cash_w = q_pct(next_cash / next_total)
            w_vec = np.array([float(next_eq_w), 0.0, 0.0, float(next_cash_w)], dtype=float)
            next_vol = float(np.sqrt(max(0.0, float(w_vec @ cov4 @ w_vec))))
            if (
                next_eq_w > q_pct(client.max_equity_pct)
                or next_cash_w < q_pct(client.liquidity_requirement_pct)
                or next_vol > float(client.max_volatility_ceiling) + 1e-4
            ):
                break
            sim_cash = next_cash
            sim_eq_mv = next_eq_mv
            expected_max_trades = k

        assert expected_max_trades > 0

        num_workers = 12
        start_barrier = threading.Barrier(num_workers)

        def worker(i: int) -> tuple[str, str]:
            s = factory()
            tx_id = f"TX-INV10-{i}"
            try:
                start_barrier.wait(timeout=10)
                tx = orch.execution_agent.execute_trade(
                    db=s,
                    tx_id=tx_id,
                    client_id="INV-10",
                    action=TradeAction.BUY,
                    asset_class=AssetClass.EQUITY,
                    quantity=qty_per_trade,
                    market=market,
                )
                return ("EXECUTED", tx.tx_id)
            except ComplianceRejectionError:
                return ("REJECTED", tx_id)
            finally:
                s.close()

        # No external lock: ExecutionAgent's AccountLockManager + DB guard must synchronize all 12 threads
        with ThreadPoolExecutor(max_workers=num_workers) as pool:
            outcomes = list(pool.map(worker, range(num_workers)))

        executed_ids = [tx_id for status, tx_id in outcomes if status == "EXECUTED"]
        rejected_ids = [tx_id for status, tx_id in outcomes if status == "REJECTED"]

        assert len(outcomes) == num_workers
        assert len(executed_ids) + len(rejected_ids) == num_workers
        assert len(executed_ids) == expected_max_trades
        assert len(rejected_ids) == num_workers - expected_max_trades
        assert len(set(executed_ids)) == expected_max_trades  # Zero duplicate transactions

        db_session.expire_all()
        tx_rows = db_session.query(TransactionORM).filter(TransactionORM.client_id == "INV-10").all()
        assert len(tx_rows) == expected_max_trades
        assert {r.tx_id for r in tx_rows} == set(executed_ids)

        decisions = (
            db_session.query(ComplianceDecisionORM)
            .filter(ComplianceDecisionORM.client_id == "INV-10")
            .all()
        )
        assert sum(1 for d in decisions if d.status == ComplianceStatus.APPROVED.value) == expected_max_trades
        assert sum(1 for d in decisions if d.status == ComplianceStatus.REJECTED.value) == len(rejected_ids)

        snap = orch.portfolio_engine.build_snapshot(db_session, "INV-10", market.prices)
        expected_cash = q_money(client.initial_capital - (total_debit_per_trade * Decimal(expected_max_trades)))
        expected_qty = q_qty(qty_per_trade * Decimal(expected_max_trades))

        assert snap.cash_balance >= Decimal("0.00")
        assert snap.cash_balance == expected_cash
        assert snap.holdings[AssetClass.EQUITY].quantity == expected_qty
        assert snap.allocations[AssetClass.EQUITY] <= client.max_equity_pct
        assert snap.allocations[AssetClass.CASH] >= client.liquidity_requirement_pct
        assert snap.total_value == q_money(snap.cash_balance + snap.holdings[AssetClass.EQUITY].market_value)
        assert abs(sum(snap.allocations.values()) - Decimal("1.0000")) <= Decimal("0.0002")

    def test_invariant_10b_concurrent_multi_client_execution_without_external_lock(self, db_session, isolated_env):
        """INVARIANT 10B: Genuine multi-client concurrent execution using independent DB sessions and no external locks."""
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=10)
        market = orch.get_current_market()
        factory = get_session_factory()

        # 2 concurrent BUY orders per client across 10 accounts = 20 simultaneous workers
        jobs = [(c.client_id, idx) for c in clients for idx in range(2)]
        barrier = threading.Barrier(len(jobs))

        def run_job(job: tuple[str, int]) -> tuple[str, str, str]:
            cid, idx = job
            s = factory()
            tx_id = f"TX-INV10B-{cid}-{idx}"
            try:
                barrier.wait(timeout=10)
                orch.execution_agent.execute_trade(
                    db=s,
                    tx_id=tx_id,
                    client_id=cid,
                    action=TradeAction.BUY,
                    asset_class=AssetClass.FIXED_INCOME,
                    quantity=Decimal("25"),
                    market=market,
                )
                return ("EXECUTED", cid, tx_id)
            except ComplianceRejectionError:
                return ("REJECTED", cid, tx_id)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            results = list(pool.map(run_job, jobs))

        assert len(results) == 20
        assert all(status in ("EXECUTED", "REJECTED") for status, _, _ in results)

        db_session.expire_all()
        unit_price = q_price(market.prices[AssetClass.FIXED_INCOME])
        fee_per_trade = orch.portfolio_engine.calculate_transaction_cost(q_money(Decimal("25") * unit_price))
        debit_per_trade = q_money(Decimal("25") * unit_price + fee_per_trade)

        for c in clients:
            c_exec = [r for r in results if r[1] == c.client_id and r[0] == "EXECUTED"]
            snap = orch.portfolio_engine.build_snapshot(db_session, c.client_id, market.prices)
            assert snap.cash_balance == q_money(c.initial_capital - debit_per_trade * Decimal(len(c_exec)))
            assert snap.holdings[AssetClass.FIXED_INCOME].quantity == q_qty(Decimal("25") * Decimal(len(c_exec)))
            assert snap.cash_balance >= Decimal("0.00")

    def test_session_factory_concurrent_first_init_no_deadlock(self, isolated_env):
        """REGRESSION 2A: Concurrent first-time get_session_factory() initialization must not deadlock."""
        db_url, _ = isolated_env
        if db_session_mod._engine is not None:
            db_session_mod._engine.dispose()
        db_session_mod._engine = None
        db_session_mod._SessionLocal = None

        num_threads = 16
        barrier = threading.Barrier(num_threads)

        def init_worker(_i: int):
            barrier.wait(timeout=5)
            return get_session_factory()

        with ThreadPoolExecutor(max_workers=num_threads) as pool:
            futures = [pool.submit(init_worker, i) for i in range(num_threads)]
            factories = [f.result(timeout=5) for f in futures]

        assert len({id(f) for f in factories}) == 1
        assert db_session_mod._engine is not None
        db_session_mod.reset_engine(db_url)

    def test_cash_yield_accrual_applied_at_most_once_per_month(self, db_session, isolated_env):
        """REGRESSION 3A: Cash yield cannot be accrued twice for the same client and simulation month."""
        _, orch = isolated_env
        orch.client_agent.register_client(
            db_session,
            _make_client_req("INV-YIELD", capital="100000.00", max_eq="0.0000", max_fi="0.0000", max_alt="0.0000", liq="1.0000"),
        )
        timeline = MarketSimulator(seed=42, months=2).generate()
        month1 = timeline[1]

        res1 = orch._process_single_client_month("INV-YIELD", "SIM-YIELD-IDEM", month1, 0.03, True)
        assert res1["error"] is None
        db_session.expire_all()
        cash_after_first = orch.portfolio_engine.get_portfolio_orm(db_session, "INV-YIELD").cash_balance

        # Re-processing the same (simulation_id, client_id, month_index) must NOT double-credit interest
        res2 = orch._process_single_client_month("INV-YIELD", "SIM-YIELD-IDEM", month1, 0.03, True)
        # Snapshot unique constraint prevents duplicate snapshot row, while cash yield itself must remain single-applied
        db_session.expire_all()
        cash_after_second = orch.portfolio_engine.get_portfolio_orm(db_session, "INV-YIELD").cash_balance
        assert cash_after_second == cash_after_first
        assert (
            db_session.query(CashYieldAccrualORM)
            .filter(
                CashYieldAccrualORM.simulation_id == "SIM-YIELD-IDEM",
                CashYieldAccrualORM.client_id == "INV-YIELD",
                CashYieldAccrualORM.month_index == 1,
            )
            .count()
            == 1
        )
        assert res2["error"] is not None  # Duplicate snapshot write blocked by DB uniqueness

    def test_simulation_partial_and_failed_status_on_account_errors(self, db_session, isolated_env, monkeypatch):
        """REGRESSION 3C: Account processing failures must produce PARTIAL/FAILED status and never count 0-valued portfolios."""
        _, orch = isolated_env
        orig_fn = orch._process_single_client_month

        # Inject deterministic failure on CLI-002 only -> PARTIAL simulation
        def partial_fail(client_id, simulation_id, market, rebalance_threshold, is_sqlite):
            if client_id == "CLI-002" and market.month_index == 1:
                raise RuntimeError("Injected account failure on CLI-002")
            return orig_fn(client_id, simulation_id, market, rebalance_threshold, is_sqlite)

        # Actually inject failure inside portfolio_engine.build_snapshot so _process_single_client_month catches it natively
        orig_build = orch.portfolio_engine.build_snapshot

        def fail_cli002_build(db, client_id, prices):
            if client_id == "CLI-002" and float(prices[AssetClass.EQUITY]) != 100.0:
                raise RuntimeError("Injected valuation error for CLI-002")
            return orig_build(db, client_id, prices)

        monkeypatch.setattr(orch.portfolio_engine, "build_snapshot", fail_cli002_build)
        sim_partial = orch.run_simulation(db_session, seed=42, months=2, client_count=4, reset_portfolios=True)
        assert sim_partial.status == "PARTIAL"
        assert sim_partial.failed_operations_count >= 1
        assert len(sim_partial.failures) == sim_partial.failed_operations_count
        assert any(f["client_id"] == "CLI-002" for f in sim_partial.failures)
        # CLI-002 must be excluded from final valid client_results rather than counted as $0
        assert all(r["client_id"] != "CLI-002" for r in sim_partial.client_results)
        assert len(sim_partial.client_results) == 3

        # Inject failure across ALL accounts -> FAILED simulation
        def fail_all_build(db, client_id, prices):
            raise RuntimeError("Injected systemic failure")

        monkeypatch.setattr(orch.portfolio_engine, "build_snapshot", fail_all_build)
        sim_failed = orch.run_simulation(db_session, seed=42, months=1, client_count=2, reset_portfolios=True)
        assert sim_failed.status == "FAILED"
        assert sim_failed.failed_operations_count >= 2
        assert sim_failed.final_aum == Decimal("0.00")
        assert len(sim_failed.client_results) == 0
