"""Adversarial & edge-case tests verifying strict rejection and zero state corruption."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import pytest
from sqlalchemy.exc import IntegrityError

from backend.src.core.decimal_utils import q_money, q_price, q_qty
from backend.src.core.exceptions import (
    AccountIsolationError,
    ComplianceBypassAttemptError,
    ComplianceRejectionError,
    DuplicateTransactionError,
)
from backend.src.database.orm import (
    AssetHoldingORM,
    AuditLogORM,
    ComplianceDecisionORM,
    PortfolioORM,
    TransactionORM,
)
from backend.src.database.session import get_session_factory
from backend.src.models.domain import AssetClass, InvestmentObjective, RiskTolerance, TradeAction
from backend.src.models.schemas import ClientCreateRequest


class TestAdversarialScenarios:
    def test_negative_and_zero_quantity_rejected(self, api_client, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)

        resp_neg = api_client.post(
            "/api/trades/propose",
            json={"client_id": "CLI-001", "action": "BUY", "asset_class": "EQUITY", "quantity": -10},
        )
        assert resp_neg.status_code == 422

        resp_zero = api_client.post(
            "/api/trades/execute",
            json={"tx_id": "ADV-ZERO", "client_id": "CLI-001", "action": "BUY", "asset_class": "EQUITY", "quantity": 0},
        )
        assert resp_zero.status_code == 422

    def test_malformed_request_and_non_tradeable_cash(self, api_client, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)

        resp_cash = api_client.post(
            "/api/trades/propose",
            json={"client_id": "CLI-001", "action": "BUY", "asset_class": "CASH", "quantity": 100},
        )
        assert resp_cash.status_code == 422

        resp_bad_json = api_client.post("/api/clients", json={"name": "X"})
        assert resp_bad_json.status_code == 422

    def test_invalid_client_id_rejected(self, api_client, db_session, isolated_env):
        resp = api_client.post(
            "/api/trades/execute",
            json={
                "tx_id": "ADV-NOCLIENT",
                "client_id": "NON-EXISTENT-999",
                "action": "BUY",
                "asset_class": "EQUITY",
                "quantity": 10,
            },
        )
        assert resp.status_code == 422
        assert resp.json()["error_code"] == "COMPLIANCE_REJECTED"

    def test_missing_market_data_rejected_by_compliance(self, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)
        bad_market = orch.get_current_market()
        bad_market.prices = {AssetClass.FIXED_INCOME: Decimal("100.0000")}  # Missing EQUITY

        with pytest.raises(ComplianceRejectionError) as exc:
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="ADV-MISSING-PX",
                client_id="CLI-001",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("10"),
                market=bad_market,
            )
        assert exc.value.details["violation_category"] == "MISSING_MARKET_PRICE"

    def test_cannot_execute_previously_rejected_proposal(self, api_client, db_session, isolated_env):
        _, orch = isolated_env
        # CLI-001 is conservative and restricts ALTERNATIVE
        orch.client_agent.seed_synthetic_clients(db_session, count=1)

        propose_resp = api_client.post(
            "/api/trades/propose",
            json={
                "tx_id": "ADV-REJ-01",
                "client_id": "CLI-001",
                "action": "BUY",
                "asset_class": "ALTERNATIVE",
                "quantity": 25,
            },
        )
        assert propose_resp.status_code == 200
        assert propose_resp.json()["compliance_decision"]["status"] == "REJECTED"

        exec_resp = api_client.post(
            "/api/trades/execute",
            json={
                "tx_id": "ADV-REJ-01",
                "client_id": "CLI-001",
                "action": "BUY",
                "asset_class": "ALTERNATIVE",
                "quantity": 25,
            },
        )
        assert exec_resp.status_code == 422
        assert exec_resp.json()["error_code"] == "COMPLIANCE_REJECTED"

    def test_concurrent_duplicate_tx_id_executes_exactly_once(self, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.register_client(
            db_session,
            ClientCreateRequest(
                client_id="ADV-CONC",
                name="Concurrent Dup",
                risk_tolerance=RiskTolerance.BALANCED,
                investment_objective=InvestmentObjective.BALANCED_GROWTH,
                investment_horizon_years=10,
                initial_capital=Decimal("100000.00"),
                liquidity_requirement_pct=Decimal("0.0500"),
                max_equity_pct=Decimal("0.8000"),
                max_fixed_income_pct=Decimal("0.8000"),
                max_alternative_pct=Decimal("0.3000"),
                max_cash_pct=Decimal("1.0000"),
                max_volatility_ceiling=Decimal("0.2500"),
            ),
        )
        market = orch.get_current_market()
        factory = get_session_factory()

        def submit_same(_i: int):
            s = factory()
            try:
                barrier.wait(timeout=10)
                tx = orch.execution_agent.execute_trade(
                    db=s,
                    tx_id="ADV-SAME-TX",
                    client_id="ADV-CONC",
                    action=TradeAction.BUY,
                    asset_class=AssetClass.EQUITY,
                    quantity=Decimal("50"),
                    market=market,
                )
                return tx.tx_id
            finally:
                s.close()

        barrier = threading.Barrier(8)
        with ThreadPoolExecutor(max_workers=8) as pool:
            res = list(pool.map(submit_same, range(8)))

        assert all(r == "ADV-SAME-TX" for r in res)
        db_session.expire_all()
        assert db_session.query(TransactionORM).filter(TransactionORM.tx_id == "ADV-SAME-TX").count() == 1
        snap = orch.portfolio_engine.build_snapshot(db_session, "ADV-CONC", market.prices)
        unit_price = q_price(market.prices[AssetClass.EQUITY])
        notional = q_money(Decimal("50") * unit_price)
        fee = orch.portfolio_engine.calculate_transaction_cost(notional)
        assert snap.holdings[AssetClass.EQUITY].quantity == Decimal("50.000000")
        assert snap.cash_balance == q_money(Decimal("100000.00") - notional - fee)

    def test_unauthorized_api_key_blocked_when_configured(self, api_client, monkeypatch):
        monkeypatch.setenv("API_AUTH_KEY", "super-secret-yubi-key")
        from backend.src.core.config import get_settings
        get_settings.cache_clear()
        try:
            resp_no_key = api_client.get("/api/clients")
            assert resp_no_key.status_code == 401

            resp_bad_key = api_client.get("/api/clients", headers={"X-API-Key": "wrong"})
            assert resp_bad_key.status_code == 401

            resp_good_key = api_client.get("/api/clients", headers={"X-API-Key": "super-secret-yubi-key"})
            assert resp_good_key.status_code == 200
        finally:
            monkeypatch.delenv("API_AUTH_KEY", raising=False)
            get_settings.cache_clear()

    def test_bypass_compliance_attempt_blocked(self, db_session, isolated_env):
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)
        market = orch.get_current_market()

        # Propose valid equity order, then try executing with forged/mismatched payload against decision ID
        dec = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="ADV-FORGE",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("10"),
            market=market,
        )
        db_session.commit()

        with pytest.raises(ComplianceBypassAttemptError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="ADV-FORGE",
                client_id="CLI-001",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,  # Tampered asset class!
                quantity=Decimal("10"),
                market=market,
                expected_decision_id=dec.decision_id,
            )

    def test_cross_client_decision_and_tx_id_reuse_blocked(self, db_session, isolated_env):
        """Cross-client reuse of compliance decision IDs and proposal tx_ids must be rejected independently."""
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=2)
        market = orch.get_current_market()

        # Client 1 gets a valid proposal decision (no execution yet)
        dec_c1 = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="ADV-CROSS-TX",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("10"),
            market=market,
            persist=True,
        )
        db_session.commit()
        assert dec_c1.status.value == "APPROVED"

        # 1. ComplianceAgent must reject Client 2 proposing the same tx_id even before execution
        dec_c2 = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="ADV-CROSS-TX",
            client_id="CLI-002",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("10"),
            market=market,
            persist=True,
        )
        db_session.commit()
        assert dec_c2.status.value == "REJECTED"
        assert dec_c2.violation_category == "ACCOUNT_ISOLATION_BREACH"

        # 2. ExecutionAgent must reject Client 2 passing Client 1's decision_id
        with pytest.raises(AccountIsolationError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="ADV-CROSS-NEW",
                client_id="CLI-002",
                action=TradeAction.BUY,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("10"),
                market=market,
                expected_decision_id=dec_c1.decision_id,
            )

        # 3. Same client attempting to validate same tx_id with a different payload must be rejected
        dec_conflict = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="ADV-CROSS-TX",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("25"),
            market=market,
            persist=True,
        )
        db_session.commit()
        assert dec_conflict.status.value == "REJECTED"
        assert dec_conflict.violation_category == "TX_ID_PAYLOAD_CONFLICT"

        # Both client portfolios remain completely untouched
        snap1 = orch.portfolio_engine.build_snapshot(db_session, "CLI-001", market.prices)
        snap2 = orch.portfolio_engine.build_snapshot(db_session, "CLI-002", market.prices)
        assert snap1.holdings[AssetClass.FIXED_INCOME].quantity == Decimal("0.000000")
        assert snap2.holdings[AssetClass.FIXED_INCOME].quantity == Decimal("0.000000")

    def test_exact_retry_with_consumed_approval_and_changed_payload_retries(self, db_session, isolated_env):
        """Exact retry with original consumed approval returns existing tx; changed payloads fail cleanly."""
        _, orch = isolated_env
        orch.client_agent.seed_synthetic_clients(db_session, count=1)
        market = orch.get_current_market()

        dec = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="ADV-RETRY-01",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("20"),
            market=market,
            persist=True,
        )
        db_session.commit()

        tx1 = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="ADV-RETRY-01",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("20"),
            market=market,
            expected_decision_id=dec.decision_id,
        )
        snap_after = orch.portfolio_engine.build_snapshot(db_session, "CLI-001", market.prices)

        # Exact retry with the now-consumed decision_id must return original tx without double-debiting
        tx_retry = orch.execution_agent.execute_trade(
            db=db_session,
            tx_id="ADV-RETRY-01",
            client_id="CLI-001",
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("20"),
            market=market,
            expected_decision_id=dec.decision_id,
        )
        assert tx_retry.tx_id == tx1.tx_id
        snap_retry = orch.portfolio_engine.build_snapshot(db_session, "CLI-001", market.prices)
        assert snap_retry.cash_balance == snap_after.cash_balance
        assert snap_retry.holdings[AssetClass.FIXED_INCOME].quantity == Decimal("20.000000")

        # Changed quantity or changed asset class on retry must raise DuplicateTransactionError
        with pytest.raises(DuplicateTransactionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="ADV-RETRY-01",
                client_id="CLI-001",
                action=TradeAction.BUY,
                asset_class=AssetClass.FIXED_INCOME,
                quantity=Decimal("30"),
                market=market,
            )
        with pytest.raises(DuplicateTransactionError):
            orch.execution_agent.execute_trade(
                db=db_session,
                tx_id="ADV-RETRY-01",
                client_id="CLI-001",
                action=TradeAction.BUY,
                asset_class=AssetClass.EQUITY,
                quantity=Decimal("20"),
                market=market,
            )

    def test_invalid_client_attempt_persists_audit_log(self, api_client, db_session, isolated_env):
        """Invalid client trade attempts must be rejected AND recorded in audit_logs."""
        resp = api_client.post(
            "/api/trades/execute",
            json={
                "tx_id": "ADV-AUDIT-NOCLIENT",
                "client_id": "GHOST-CLIENT-404",
                "action": "BUY",
                "asset_class": "EQUITY",
                "quantity": 10,
            },
        )
        assert resp.status_code == 422

        db_session.expire_all()
        audit = (
            db_session.query(AuditLogORM)
            .filter(AuditLogORM.tx_id == "ADV-AUDIT-NOCLIENT", AuditLogORM.client_id == "GHOST-CLIENT-404")
            .first()
        )
        assert audit is not None
        assert audit.outcome == "REJECTED"
        assert audit.details.get("violation_category") == "INVALID_CLIENT"

    def test_database_constraints_reject_invalid_transactions_and_ownership(self, db_session, isolated_env):
        """Database constraints independently reject missing approvals, rejected approvals, cross-client FKs, and negatives."""
        _, orch = isolated_env
        clients = orch.client_agent.seed_synthetic_clients(db_session, count=2)
        c1, c2 = clients[0], clients[1]
        p1 = orch.portfolio_engine.get_portfolio_orm(db_session, c1.client_id)
        p2 = orch.portfolio_engine.get_portfolio_orm(db_session, c2.client_id)
        market = orch.get_current_market()

        # 1. Transaction without compliance_decision_id -> IntegrityError
        db_session.add(
            TransactionORM(
                tx_id="DB-NO-DEC",
                client_id=c1.client_id,
                portfolio_id=p1.portfolio_id,
                compliance_decision_id=None,  # type: ignore[arg-type]
                compliance_status="APPROVED",
                action="BUY",
                asset_class="FIXED_INCOME",
                quantity=Decimal("10.000000"),
                execution_price=Decimal("100.0000"),
                notional_amount=Decimal("1000.00"),
                transaction_cost=Decimal("1.00"),
                status="EXECUTED",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # 2. Transaction referencing a REJECTED compliance decision -> IntegrityError
        rej_dec = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="DB-REJ-DEC",
            client_id=c1.client_id,
            action=TradeAction.BUY,
            asset_class=AssetClass.ALTERNATIVE,
            quantity=Decimal("10"),
            market=market,
            persist=True,
        )
        db_session.commit()
        assert rej_dec.status.value == "REJECTED"

        db_session.add(
            TransactionORM(
                tx_id="DB-LINK-REJ",
                client_id=c1.client_id,
                portfolio_id=p1.portfolio_id,
                compliance_decision_id=rej_dec.decision_id,
                compliance_status="APPROVED",
                action="BUY",
                asset_class="ALTERNATIVE",
                quantity=Decimal("10.000000"),
                execution_price=Decimal("100.0000"),
                notional_amount=Decimal("1000.00"),
                transaction_cost=Decimal("1.00"),
                status="EXECUTED",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # 3. Transaction linking Client 1's APPROVED decision to Client 2 -> IntegrityError
        app_dec = orch.compliance_agent.validate_trade(
            db=db_session,
            tx_id="DB-APP-DEC-C1",
            client_id=c1.client_id,
            action=TradeAction.BUY,
            asset_class=AssetClass.FIXED_INCOME,
            quantity=Decimal("10"),
            market=market,
            persist=True,
        )
        db_session.commit()

        db_session.add(
            TransactionORM(
                tx_id="DB-CROSS-DEC",
                client_id=c2.client_id,
                portfolio_id=p2.portfolio_id,
                compliance_decision_id=app_dec.decision_id,
                compliance_status="APPROVED",
                action="BUY",
                asset_class="FIXED_INCOME",
                quantity=Decimal("10.000000"),
                execution_price=Decimal("100.0000"),
                notional_amount=Decimal("1000.00"),
                transaction_cost=Decimal("1.00"),
                status="EXECUTED",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # 4. Transaction linking Client 1 to Client 2's portfolio -> IntegrityError
        db_session.add(
            TransactionORM(
                tx_id="DB-CROSS-PORT",
                client_id=c1.client_id,
                portfolio_id=p2.portfolio_id,
                compliance_decision_id=app_dec.decision_id,
                compliance_status="APPROVED",
                action="BUY",
                asset_class="FIXED_INCOME",
                quantity=Decimal("10.000000"),
                execution_price=Decimal("100.0000"),
                notional_amount=Decimal("1000.00"),
                transaction_cost=Decimal("1.00"),
                status="EXECUTED",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # 5. AssetHolding linking Client 1 to Client 2's portfolio -> IntegrityError
        db_session.add(
            AssetHoldingORM(
                portfolio_id=p2.portfolio_id,
                client_id=c1.client_id,
                asset_class="FIXED_INCOME",
                ticker="FI_IG_BOND",
                quantity=Decimal("5.000000"),
                average_cost=Decimal("100.0000"),
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # 6. Negative cash balance or negative holding quantity -> IntegrityError
        p1_row = db_session.query(PortfolioORM).filter(PortfolioORM.client_id == c1.client_id).first()
        p1_row.cash_balance = Decimal("-1.00")
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()
