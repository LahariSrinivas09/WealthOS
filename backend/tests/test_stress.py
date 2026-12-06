"""Stress tests: 50 concurrent account operations, 200-trade batches, and shock simulations."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading

from backend.src.core.decimal_utils import ZERO, q_money, q_price, q_qty
from backend.src.core.exceptions import ComplianceRejectionError
from backend.src.database.orm import (
    ComplianceDecisionORM,
    PortfolioMonthlySnapshotORM,
    PortfolioORM,
    TransactionORM,
)
from backend.src.database.session import get_session_factory
from backend.src.models.domain import AssetClass, ComplianceStatus, MarketRegime, TradeAction
from simulation.market_simulator import MarketSimulator


class TestStressScenarios:
    def test_50_concurrent_client_trades_and_isolation(self, db_session, isolated_env):
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=50)
        market = orch.get_current_market()
        factory = get_session_factory()

        unit_price = q_price(market.prices[AssetClass.FIXED_INCOME])
        qty = q_qty(Decimal("100"))
        notional = q_money(qty * unit_price)
        fee = q_money((notional * Decimal(orch.bps)) / Decimal("10000"))
        total_debit = q_money(notional + fee)

        barrier = threading.Barrier(len(clients))

        def execute_for_client(idx: int) -> tuple[bool, str, str]:
            cid = clients[idx].client_id
            tx_id = f"STRESS-50-{cid}"
            s = factory()
            try:
                barrier.wait(timeout=15)
                tx = orch.execution_agent.execute_trade(
                    db=s,
                    tx_id=tx_id,
                    client_id=cid,
                    action=TradeAction.BUY,
                    asset_class=AssetClass.FIXED_INCOME,
                    quantity=qty,
                    market=market,
                )
                return (True, cid, tx.tx_id)
            except ComplianceRejectionError:
                return (False, cid, tx_id)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=len(clients)) as pool:
            results = list(pool.map(execute_for_client, range(len(clients))))

        assert all(ok for ok, _, _ in results)
        tx_ids = [tx_id for _, _, tx_id in results]
        assert len(set(tx_ids)) == 50  # Transaction uniqueness

        db_session.expire_all()
        all_tx = db_session.query(TransactionORM).all()
        assert len(all_tx) == 50
        assert {t.client_id for t in all_tx} == {c.client_id for c in clients}

        for c in clients:
            portfolio = orch.portfolio_engine.get_portfolio_orm(db_session, c.client_id)
            snap = orch.portfolio_engine.build_snapshot(db_session, c.client_id, market.prices)
            expected_cash = q_money(c.initial_capital - total_debit)
            assert snap.cash_balance == expected_cash
            assert snap.holdings[AssetClass.FIXED_INCOME].quantity == qty
            assert snap.total_value == q_money(snap.cash_balance + snap.holdings[AssetClass.FIXED_INCOME].market_value)
            # Accounting reconciliation identity
            net_gain = snap.total_value - q_money(c.initial_capital)
            assert abs(net_gain - (snap.realized_pnl + snap.unrealized_pnl - portfolio.total_transaction_costs)) <= Decimal("0.01")

    def test_large_batch_200_sequential_and_concurrent_trades(self, db_session, isolated_env):
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=20)
        market = orch.get_current_market()
        factory = get_session_factory()

        unit_price_fi = q_price(market.prices[AssetClass.FIXED_INCOME])
        unit_price_alt = q_price(market.prices[AssetClass.ALTERNATIVE])

        # Mix eligible FIXED_INCOME buys and ALTERNATIVE buys (some clients restrict ALTERNATIVE) to exercise both paths
        def run_batch(i: int) -> tuple[str, str, str, AssetClass, Decimal]:
            cid = clients[i % 20].client_id
            asset = AssetClass.ALTERNATIVE if i % 5 == 0 else AssetClass.FIXED_INCOME
            qty = q_qty(Decimal("5"))
            tx_id = f"BATCH-{i:04d}"
            s = factory()
            try:
                orch.execution_agent.execute_trade(
                    db=s,
                    tx_id=tx_id,
                    client_id=cid,
                    action=TradeAction.BUY,
                    asset_class=asset,
                    quantity=qty,
                    market=market,
                )
                return ("EXECUTED", cid, tx_id, asset, qty)
            except ComplianceRejectionError:
                return ("REJECTED", cid, tx_id, asset, qty)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(run_batch, range(200)))

        executed_ops = [o for o in outcomes if o[0] == "EXECUTED"]
        rejected_ops = [o for o in outcomes if o[0] == "REJECTED"]
        assert len(executed_ops) + len(rejected_ops) == 200
        assert len(executed_ops) > 0
        assert len(rejected_ops) > 0  # Restricted clients reject ALTERNATIVE orders
        assert len({o[1] for o in outcomes}) == 20  # All 20 accounts exercised

        db_session.expire_all()
        tx_rows = db_session.query(TransactionORM).all()
        assert len(tx_rows) == len(executed_ops)
        assert {t.tx_id for t in tx_rows} == {o[2] for o in executed_ops}

        # Every executed trade must link to an APPROVED decision matching client/action/asset/qty
        for tx in tx_rows:
            dec = (
                db_session.query(ComplianceDecisionORM)
                .filter(ComplianceDecisionORM.decision_id == tx.compliance_decision_id)
                .first()
            )
            assert dec is not None
            assert dec.status == ComplianceStatus.APPROVED.value
            assert dec.client_id == tx.client_id
            assert dec.action == tx.action
            assert dec.asset_class == tx.asset_class
            assert q_qty(dec.quantity) == q_qty(tx.quantity)

        # Every rejected trade must have a REJECTED decision and zero TransactionORM row
        for _, cid, tx_id, _, _ in rejected_ops:
            assert db_session.query(TransactionORM).filter(TransactionORM.tx_id == tx_id).first() is None
            rej_dec = (
                db_session.query(ComplianceDecisionORM)
                .filter(ComplianceDecisionORM.tx_id == tx_id, ComplianceDecisionORM.client_id == cid)
                .first()
            )
            assert rej_dec is not None and rej_dec.status == ComplianceStatus.REJECTED.value

        # Reconcile every client's cash & holdings strictly from executed operations only (rejected did not mutate state)
        for c in clients:
            c_exec = [o for o in executed_ops if o[1] == c.client_id]
            exp_fi_qty = sum((o[4] for o in c_exec if o[3] == AssetClass.FIXED_INCOME), ZERO)
            exp_alt_qty = sum((o[4] for o in c_exec if o[3] == AssetClass.ALTERNATIVE), ZERO)
            exp_cash = q_money(c.initial_capital)
            for _, _, _, asset, q in c_exec:
                px = unit_price_fi if asset == AssetClass.FIXED_INCOME else unit_price_alt
                notional = q_money(q * px)
                fee = q_money((notional * Decimal(orch.bps)) / Decimal("10000"))
                exp_cash = q_money(exp_cash - notional - fee)

            snap = orch.portfolio_engine.build_snapshot(db_session, c.client_id, market.prices)
            assert snap.cash_balance == exp_cash
            assert snap.holdings[AssetClass.FIXED_INCOME].quantity == q_qty(exp_fi_qty)
            assert snap.holdings[AssetClass.ALTERNATIVE].quantity == q_qty(exp_alt_qty)

    def test_market_shock_and_high_volatility_stress_simulation(self, db_session, isolated_env):
        _, orch = isolated_env
        timeline = MarketSimulator(seed=99, months=24).generate()
        regimes = {m.regime for m in timeline}
        assert MarketRegime.SHOCK in regimes
        assert MarketRegime.HIGH_VOLATILITY in regimes
        assert MarketRegime.BEAR in regimes
        assert MarketRegime.BULL in regimes

        sim = orch.run_simulation(db_session, seed=99, months=24, client_count=50, reset_portfolios=True)
        assert sim.status == "COMPLETED"
        assert sim.failed_operations_count == 0
        assert sim.failures == []

        # Independently verify compliance breaches from persisted DB rows
        joined = (
            db_session.query(TransactionORM, ComplianceDecisionORM)
            .outerjoin(
                ComplianceDecisionORM,
                TransactionORM.compliance_decision_id == ComplianceDecisionORM.decision_id,
            )
            .filter(TransactionORM.simulation_id == sim.simulation_id)
            .all()
        )
        assert len(joined) == sim.total_trades_executed
        for tx, dec in joined:
            assert dec is not None
            assert dec.status == ComplianceStatus.APPROVED.value
            assert dec.client_id == tx.client_id
            assert dec.action == tx.action
            assert dec.asset_class == tx.asset_class
            assert q_qty(dec.quantity) == q_qty(tx.quantity)
        assert sim.compliance_breaches_executed == 0

        # Independently verify worst max drawdown from stored PortfolioMonthlySnapshotORM records
        snaps_by_client: dict[str, list[float]] = {}
        for row in (
            db_session.query(PortfolioMonthlySnapshotORM)
            .filter(PortfolioMonthlySnapshotORM.simulation_id == sim.simulation_id)
            .order_by(PortfolioMonthlySnapshotORM.month_index.asc())
            .all()
        ):
            snaps_by_client.setdefault(row.client_id, []).append(float(row.total_value))

        assert len(snaps_by_client) == 50
        independent_worst_dd = 0.0
        for cid, vals in snaps_by_client.items():
            assert len(vals) == 25  # months 0..24
            peak = vals[0]
            for v in vals:
                peak = max(peak, v)
                dd = ((peak - v) / peak) * 100.0 if peak > 0 else 0.0
                independent_worst_dd = max(independent_worst_dd, dd)

        assert abs(sim.worst_max_drawdown_pct - round(independent_worst_dd, 4)) <= 0.001

        # Independently verify final AUM using final simulation month's market prices
        final_prices = timeline[-1].prices
        independent_final_aum = ZERO
        for p in db_session.query(PortfolioORM).all():
            snap = orch.portfolio_engine.build_snapshot(db_session, p.client_id, final_prices)
            assert snap.cash_balance >= Decimal("0.00")
            assert snap.total_value > Decimal("0.00")
            independent_final_aum = q_money(independent_final_aum + snap.total_value)

        assert sim.final_aum == independent_final_aum
