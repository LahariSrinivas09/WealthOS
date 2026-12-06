"""Agent 2: Market Intelligence Agent - processes market snapshots, regimes, volatility, and stress indicators."""

import time
from typing import Dict, List
from sqlalchemy.orm import Session

from backend.src.agents.base import BaseAgent
from backend.src.core.decimal_utils import q_price
from backend.src.database.orm import MarketDataORM
from backend.src.models.domain import AssetClass, MarketConditionSnapshot, MarketRegime
from simulation.market_simulator import MarketSimulator


class MarketIntelligenceAgent(BaseAgent):
    """Processes simulated market feeds into actionable return, volatility, covariance, and stress signals."""

    def __init__(self) -> None:
        super().__init__(
            name="MarketIntelligenceAgent",
            responsibility="Analyze simulated market prices, returns, volatility, trends, and systemic stress regimes.",
        )

    def persist_market_series(
        self,
        db: Session,
        simulation_id: str,
        snapshots: List[MarketConditionSnapshot],
    ) -> None:
        """Persist generated market snapshots in normalized MarketDataORM rows."""
        for snap in snapshots:
            for asset in AssetClass:
                db.add(
                    MarketDataORM(
                        simulation_id=simulation_id,
                        month_index=snap.month_index,
                        timestamp=snap.timestamp,
                        regime=snap.regime.value,
                        asset_class=asset.value,
                        price=q_price(snap.prices[asset]),
                        monthly_return=snap.monthly_returns[asset],
                        annualized_volatility=snap.annualized_volatility[asset],
                        trend_signal=snap.trend_signals[asset],
                        stress_index=snap.stress_index,
                    )
                )
        db.commit()

    def analyze_snapshot(self, snapshot: MarketConditionSnapshot) -> Dict[str, object]:
        """Produce structured market intelligence indicators for strategy and risk agents."""
        start = time.perf_counter()
        if snapshot.regime in (MarketRegime.SHOCK, MarketRegime.HIGH_VOLATILITY) or snapshot.stress_index >= 0.70:
            signal = "STRESS_DEFENSIVE"
        elif snapshot.regime == MarketRegime.BEAR or snapshot.stress_index >= 0.45:
            signal = "CAUTIOUS"
        elif snapshot.regime == MarketRegime.BULL and snapshot.stress_index < 0.30:
            signal = "RISK_ON"
        else:
            signal = "NEUTRAL"

        report = {
            "month_index": snapshot.month_index,
            "regime": snapshot.regime.value,
            "market_signal": signal,
            "stress_index": snapshot.stress_index,
            "expected_returns": {k.value: v for k, v in snapshot.expected_returns.items()},
            "annualized_volatility": {k.value: v for k, v in snapshot.annualized_volatility.items()},
            "trend_signals": {k.value: v for k, v in snapshot.trend_signals.items()},
        }
        self._timed_record(
            start,
            success=True,
            summary={"month": snapshot.month_index, "regime": snapshot.regime.value, "signal": signal},
        )
        return report

    def generate_and_load_market(
        self,
        db: Session,
        simulation_id: str,
        seed: int = 42,
        months: int = 24,
    ) -> List[MarketConditionSnapshot]:
        """Generate a reproducible market timeline and persist it to DB."""
        sim = MarketSimulator(seed=seed, months=months)
        snapshots = sim.generate()
        self.persist_market_series(db, simulation_id, snapshots)
        return snapshots
