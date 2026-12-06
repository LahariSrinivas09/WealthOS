"""Agent 4: Risk Management Agent - exposure, concentration, VaR, drawdown, and risk ceiling evaluation."""

import time
from typing import Dict, List
import numpy as np

from backend.src.agents.base import BaseAgent
from backend.src.core.decimal_utils import ZERO
from backend.src.database.orm import ClientORM
from backend.src.models.domain import (
    AssetClass,
    MarketConditionSnapshot,
    PortfolioSnapshot,
    RiskEvaluation,
)


class RiskManagementAgent(BaseAgent):
    """Evaluates real-time portfolio risk using market covariance and portfolio exposures."""

    def __init__(self) -> None:
        super().__init__(
            name="RiskManagementAgent",
            responsibility="Compute exposure, HHI concentration, volatility, VaR (95%/99%), and drawdown limits.",
        )

    @staticmethod
    def compute_portfolio_volatility(
        weights: Dict[AssetClass, float],
        market: MarketConditionSnapshot,
    ) -> float:
        """Compute annualized portfolio volatility sqrt(w^T Sigma w)."""
        cov4 = np.zeros((4, 4), dtype=float)
        cov4[:3, :3] = np.array(market.covariance_matrix, dtype=float)
        cash_vol = float(market.annualized_volatility.get(AssetClass.CASH, 0.004))
        cov4[3, 3] = cash_vol * cash_vol

        w = np.array(
            [
                weights.get(AssetClass.EQUITY, 0.0),
                weights.get(AssetClass.FIXED_INCOME, 0.0),
                weights.get(AssetClass.ALTERNATIVE, 0.0),
                weights.get(AssetClass.CASH, 0.0),
            ],
            dtype=float,
        )
        var = max(0.0, float(w @ cov4 @ w))
        return float(np.sqrt(var))

    def evaluate_portfolio(
        self,
        client: ClientORM,
        snapshot: PortfolioSnapshot,
        market: MarketConditionSnapshot,
        peak_value: float | None = None,
        historical_max_drawdown: float = 0.0,
    ) -> RiskEvaluation:
        """Run pre-trade or periodic portfolio risk evaluation from actual holdings and market covariance."""
        start = time.perf_counter()
        weights = {a: float(snapshot.allocations.get(a, ZERO)) for a in AssetClass}
        ann_vol = self.compute_portfolio_volatility(weights, market)

        # Herfindahl-Hirschman Index across the 4 asset classes
        hhi = sum(w * w for w in weights.values())

        # Expected annualized portfolio return from market expectations
        exp_ann_ret = sum(weights[a] * float(market.expected_returns[a]) for a in AssetClass)
        monthly_mu = exp_ann_ret / 12.0
        monthly_vol = ann_vol / np.sqrt(12.0)

        # Parametric Monthly Value-at-Risk (loss magnitude as positive fraction)
        var_95 = max(0.0, -(monthly_mu - 1.64485 * monthly_vol))
        var_99 = max(0.0, -(monthly_mu - 2.32635 * monthly_vol))

        cur_val = float(snapshot.total_value)
        pk = max(peak_value or cur_val, cur_val, float(client.initial_capital))
        cur_dd = max(0.0, (pk - cur_val) / pk) if pk > 0 else 0.0
        max_dd = max(historical_max_drawdown, cur_dd)

        violations: List[str] = []
        actions: List[str] = []

        if ann_vol > float(client.max_volatility_ceiling) + 1e-6:
            violations.append(
                f"Portfolio volatility {ann_vol:.2%} exceeds ceiling {float(client.max_volatility_ceiling):.2%}"
            )
            actions.append("Reduce EQUITY/ALTERNATIVE exposure and shift toward FIXED_INCOME/CASH")

        if cur_dd > float(client.max_drawdown_limit):
            violations.append(
                f"Current drawdown {cur_dd:.2%} exceeds limit {float(client.max_drawdown_limit):.2%}"
            )
            actions.append("Activate capital preservation de-risking toward minimum-variance allocation")

        if weights[AssetClass.EQUITY] > float(client.max_equity_pct) + 1e-4:
            violations.append(
                f"Equity allocation {weights[AssetClass.EQUITY]:.2%} exceeds max {float(client.max_equity_pct):.2%}"
            )
            actions.append("Trim EQUITY back within policy limit")

        if weights[AssetClass.ALTERNATIVE] > float(client.max_alternative_pct) + 1e-4:
            violations.append(
                f"Alternative allocation {weights[AssetClass.ALTERNATIVE]:.2%} exceeds max {float(client.max_alternative_pct):.2%}"
            )
            actions.append("Trim ALTERNATIVE back within policy limit")

        if weights[AssetClass.CASH] < float(client.liquidity_requirement_pct) - 1e-4:
            violations.append(
                f"Cash reserve {weights[AssetClass.CASH]:.2%} below liquidity floor {float(client.liquidity_requirement_pct):.2%}"
            )
            actions.append("Raise CASH via overweight asset liquidation")

        if hhi > 0.70 and float(client.max_cash_pct) < 1.0:
            actions.append(f"High asset concentration (HHI={hhi:.2f}); monitor diversification")

        result = RiskEvaluation(
            client_id=client.client_id,
            portfolio_volatility=round(ann_vol, 6),
            herfindahl_concentration=round(hhi, 4),
            var_95_monthly=round(var_95, 6),
            var_99_monthly=round(var_99, 6),
            current_drawdown=round(cur_dd, 6),
            max_drawdown=round(max_dd, 6),
            exposure_by_asset={a.value: round(weights[a], 4) for a in AssetClass},
            violations=violations,
            risk_reducing_actions=actions,
            within_limits=len(violations) == 0,
        )
        self._timed_record(
            start,
            success=True,
            summary={
                "client_id": client.client_id,
                "vol": round(ann_vol, 4),
                "var95": round(var_95, 4),
                "within_limits": result.within_limits,
            },
        )
        return result
