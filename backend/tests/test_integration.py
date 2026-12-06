"""Integration tests for full FastAPI endpoints, multi-agent workflow, and 50-account simulation."""

from decimal import Decimal


class TestIntegrationWorkflow:
    def test_full_client_lifecycle_and_trading_apis(self, api_client):
        # 1. Health check
        assert api_client.get("/api/health").status_code == 200

        # 2. Register a new client
        create_resp = api_client.post(
            "/api/clients",
            json={
                "client_id": "INT-001",
                "name": "Integration Institutional Trust",
                "risk_tolerance": "MODERATE",
                "investment_objective": "INCOME",
                "investment_horizon_years": 8,
                "initial_capital": 500000.00,
                "liquidity_requirement_pct": 0.10,
                "max_equity_pct": 0.45,
                "max_fixed_income_pct": 0.70,
                "max_alternative_pct": 0.15,
                "max_cash_pct": 1.00,
                "max_volatility_ceiling": 0.15,
                "max_drawdown_limit": 0.15,
                "restricted_assets": ["ALTERNATIVE"],
            },
        )
        assert create_resp.status_code == 201
        assert create_resp.json()["client_id"] == "INT-001"

        # 3. Verify client and initial portfolio
        assert api_client.get("/api/clients/INT-001").status_code == 200
        port_resp = api_client.get("/api/portfolios/INT-001")
        assert port_resp.status_code == 200
        assert Decimal(str(port_resp.json()["cash_balance"])) == Decimal("500000.00")

        # 4. Propose and execute an eligible FIXED_INCOME trade
        prop_resp = api_client.post(
            "/api/trades/propose",
            json={
                "tx_id": "INT-TX-01",
                "client_id": "INT-001",
                "action": "BUY",
                "asset_class": "FIXED_INCOME",
                "quantity": 1000,
            },
        )
        assert prop_resp.status_code == 200
        assert prop_resp.json()["compliance_decision"]["status"] == "APPROVED"

        exec_resp = api_client.post(
            "/api/trades/execute",
            json={
                "tx_id": "INT-TX-01",
                "client_id": "INT-001",
                "action": "BUY",
                "asset_class": "FIXED_INCOME",
                "quantity": 1000,
            },
        )
        assert exec_resp.status_code == 200
        assert exec_resp.json()["status"] == "EXECUTED"

        # 5. Validate compliance endpoint directly for restricted asset
        comp_resp = api_client.post(
            "/api/compliance/validate",
            json={
                "tx_id": "INT-TX-BAD",
                "client_id": "INT-001",
                "action": "BUY",
                "asset_class": "ALTERNATIVE",
                "quantity": 10,
            },
        )
        assert comp_resp.status_code == 200
        assert comp_resp.json()["status"] == "REJECTED"

        violations_resp = api_client.get("/api/compliance/violations")
        assert violations_resp.status_code == 200
        assert any(v["tx_id"] == "INT-TX-BAD" for v in violations_resp.json())

        # 6. Portfolio performance & trades list
        assert api_client.get("/api/portfolios/INT-001/performance").status_code == 200
        trades = api_client.get("/api/trades?client_id=INT-001").json()
        assert len(trades) == 1

    def test_end_to_end_50_client_24_month_simulation_api(self, api_client):
        sim_resp = api_client.post(
            "/api/simulation/run",
            json={"seed": 42, "months": 24, "client_count": 50, "rebalance_threshold": 0.03},
        )
        assert sim_resp.status_code == 200
        data = sim_resp.json()
        assert data["client_count"] == 50
        assert data["months"] == 24
        assert data["compliance_breaches_executed"] == 0
        assert data["total_trades_executed"] > 0
        assert len(data["monthly_summary"]) == 25  # month 0..24

        # Verify retrieval & analytics endpoints reflect real backend state
        sim_id = data["simulation_id"]
        assert api_client.get(f"/api/simulation/{sim_id}").status_code == 200
        assert len(api_client.get("/api/clients").json()) == 50
        assert len(api_client.get("/api/portfolios").json()) == 50
        assert len(api_client.get("/api/market/history").json()) == 25
        assert api_client.get("/api/market").status_code == 200

        overview = api_client.get("/api/analytics/overview").json()
        assert overview["managed_accounts"] == 50
        assert overview["compliance_breaches_executed"] == 0

        risk = api_client.get("/api/analytics/risk").json()
        assert risk["accounts_evaluated"] == 50

        perf = api_client.get("/api/analytics/performance").json()
        assert len(perf["clients"]) == 50

        agents = api_client.get("/api/agents/status").json()
        assert len(agents["agents"]) == 6
