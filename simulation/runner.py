"""Standalone CLI runner for WealthOS 50-client 24-month simulation."""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.src.database.session import get_session_factory, init_db
from backend.src.services.orchestrator import MultiAgentOrchestrator


def main() -> None:
    parser = argparse.ArgumentParser(description="Run WealthOS 50-client 24-month portfolio simulation")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--months", type=int, default=24)
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--output", type=str, default="data/simulation_report.json")
    args = parser.parse_args()

    init_db()
    db = get_session_factory()()
    try:
        orch = MultiAgentOrchestrator()
        sim = orch.run_simulation(
            db=db,
            seed=args.seed,
            months=args.months,
            client_count=args.clients,
            reset_portfolios=True,
        )
        summary = {
            "simulation_id": sim.simulation_id,
            "seed": sim.seed,
            "months": sim.months,
            "client_count": sim.client_count,
            "initial_aum": float(sim.initial_aum),
            "final_aum": float(sim.final_aum),
            "aggregate_return_pct": sim.aggregate_return_pct,
            "avg_sharpe_ratio": sim.avg_sharpe_ratio,
            "worst_max_drawdown_pct": sim.worst_max_drawdown_pct,
            "total_trades_proposed": sim.total_trades_proposed,
            "total_trades_executed": sim.total_trades_executed,
            "total_trades_rejected": sim.total_trades_rejected,
            "compliance_breaches_executed": sim.compliance_breaches_executed,
            "total_transaction_costs": float(sim.total_transaction_costs),
            "execution_time_seconds": sim.execution_time_seconds,
            "monthly_summary": sim.monthly_summary,
        }
        os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(json.dumps({k: v for k, v in summary.items() if k != "monthly_summary"}, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
