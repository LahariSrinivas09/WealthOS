"""Agent 3: Portfolio Strategy Agent - Constrained Mean-Variance Optimization with turnover regularization."""

import time
import uuid
from decimal import Decimal
from typing import Dict, List, Tuple
import numpy as np

from backend.src.agents.base import BaseAgent
from backend.src.core.decimal_utils import ZERO, q_money, q_pct, q_price, q_qty
from backend.src.database.orm import ClientORM
from backend.src.models.domain import (
    ALL_ASSETS,
    AssetClass,
    MarketConditionSnapshot,
    PortfolioSnapshot,
    RiskTolerance,
    TRADEABLE_ASSETS,
    TradeAction,
)
from backend.src.models.schemas import TradeProposeRequest


RISK_AVERSION_MAP: Dict[str, float] = {
    RiskTolerance.CONSERVATIVE.value: 14.0,
    RiskTolerance.MODERATE.value: 8.5,
    RiskTolerance.BALANCED.value: 5.5,
    RiskTolerance.GROWTH.value: 3.2,
    RiskTolerance.AGGRESSIVE.value: 1.8,
}


class PortfolioStrategyAgent(BaseAgent):
    """Generates constrained MVO target allocations and low-turnover rebalance trade proposals."""

    def __init__(self, transaction_cost_bps: int = 10, rebalance_threshold: float = 0.03) -> None:
        super().__init__(
            name="PortfolioStrategyAgent",
            responsibility="Compute constrained mean-variance target weights and cost-aware rebalance proposals.",
        )
        self.transaction_cost_bps = transaction_cost_bps
        self.rebalance_threshold = rebalance_threshold

    @staticmethod
    def _build_full_covariance(market: MarketConditionSnapshot) -> np.ndarray:
        """Build 4x4 annualized covariance matrix ordered as [EQUITY, FIXED_INCOME, ALTERNATIVE, CASH]."""
        cov4 = np.zeros((4, 4), dtype=float)
        cov3 = np.array(market.covariance_matrix, dtype=float)
        cov4[:3, :3] = cov3
        cash_vol = float(market.annualized_volatility.get(AssetClass.CASH, 0.004))
        cov4[3, 3] = cash_vol * cash_vol
        return cov4

    @staticmethod
    def _project_capped_simplex(
        v: np.ndarray,
        lower: np.ndarray,
        upper: np.ndarray,
        target_sum: float = 1.0,
    ) -> np.ndarray:
        """Exact O(n log n) KKT piecewise-linear projection onto {w : lower <= w <= upper, sum(w) == target_sum}."""
        low_sum = float(np.sum(lower))
        high_sum = float(np.sum(upper))
        if low_sum >= target_sum - 1e-12:
            return lower.copy()
        if high_sum <= target_sum + 1e-12:
            return upper.copy()

        # Check shift=0 fast path
        w0 = np.clip(v, lower, upper)
        if abs(float(np.sum(w0)) - target_sum) < 1e-12:
            return w0

        bps = np.unique(np.concatenate([v - upper, v - lower]))
        # Evaluate f(theta) = sum(clip(v - theta, lower, upper)) across sorted breakpoints
        vals = [float(np.sum(np.clip(v - theta, lower, upper))) for theta in bps]
        for idx in range(len(bps) - 1):
            f_lo, f_hi = vals[idx], vals[idx + 1]
            if f_lo >= target_sum >= f_hi:
                if abs(f_lo - f_hi) < 1e-15:
                    theta = float(bps[idx])
                else:
                    frac = (target_sum - f_lo) / (f_hi - f_lo)
                    theta = float(bps[idx] + frac * (bps[idx + 1] - bps[idx]))
                return np.clip(v - theta, lower, upper)
        return np.clip(v - float(bps[-1]), lower, upper)

    def compute_target_weights(
        self,
        client: ClientORM,
        current_allocations: Dict[AssetClass, Decimal],
        market: MarketConditionSnapshot,
    ) -> Dict[AssetClass, Decimal]:
        """Solve constrained Mean-Variance Optimization:
        max_w  mu^T w - (lambda / 2) w^T Sigma w - gamma ||w - w_cur||_2^2
        s.t.   sum(w) = 1, lower <= w <= upper, w^T Sigma w <= vol_ceiling^2
        """
        start = time.perf_counter()
        asset_order = [AssetClass.EQUITY, AssetClass.FIXED_INCOME, AssetClass.ALTERNATIVE, AssetClass.CASH]
        restricted = {r.upper() for r in (client.restricted_assets or [])}

        lower = np.array([0.0, 0.0, 0.0, float(client.liquidity_requirement_pct)], dtype=float)
        upper = np.array(
            [
                0.0 if AssetClass.EQUITY.value in restricted else float(client.max_equity_pct),
                0.0 if AssetClass.FIXED_INCOME.value in restricted else float(client.max_fixed_income_pct),
                0.0 if AssetClass.ALTERNATIVE.value in restricted else float(client.max_alternative_pct),
                float(client.max_cash_pct),
            ],
            dtype=float,
        )
        # Ensure feasibility if upper sum < 1 due to restrictions
        if float(np.sum(upper)) < 1.0:
            upper[3] = 1.0

        mu = np.array([float(market.expected_returns[a]) for a in asset_order], dtype=float)
        cov = self._build_full_covariance(market)
        w_cur = np.array([float(current_allocations.get(a, ZERO)) for a in asset_order], dtype=float)

        base_lambda = RISK_AVERSION_MAP.get(client.risk_tolerance, 5.5)
        horizon_factor = 1.15 if client.investment_horizon_years < 5 else (0.90 if client.investment_horizon_years > 15 else 1.0)
        stress_factor = 1.0 + 1.25 * float(market.stress_index)
        lam = base_lambda * horizon_factor * stress_factor

        # Turnover penalty proportional to transaction cost bps (higher friction reduces unnecessary rebalancing)
        gamma = max(0.015, 0.02 + (self.transaction_cost_bps / 10000.0) * 15.0)

        # Initialize at feasible uniform/current projection
        w = self._project_capped_simplex(w_cur, lower, upper)
        hessian_norm = lam * float(np.linalg.norm(cov, ord=2)) + 2.0 * gamma + 1e-6
        step_size = 0.85 / hessian_norm

        for _ in range(150):
            grad = mu - lam * (cov @ w) - 2.0 * gamma * (w - w_cur)
            w_next = self._project_capped_simplex(w + step_size * grad, lower, upper)
            if float(np.linalg.norm(w_next - w)) < 1e-8:
                w = w_next
                break
            w = w_next

        # Enforce hard volatility ceiling via convex combination with minimum-variance anchor
        vol_ceiling = float(client.max_volatility_ceiling)
        port_vol = float(np.sqrt(max(0.0, float(w @ cov @ w))))
        if port_vol > vol_ceiling and port_vol > 1e-9:
            # Safe anchor: max feasible cash + remaining in fixed income if unrestricted
            safe_anchor = np.array([0.0, 0.0, 0.0, min(upper[3], 1.0)], dtype=float)
            rem = 1.0 - safe_anchor[3]
            if rem > 1e-9 and upper[1] > 0:
                safe_anchor[1] = min(upper[1], rem)
            safe_anchor = self._project_capped_simplex(safe_anchor, lower, upper)

            lo_a, hi_a = 0.0, 1.0
            for _ in range(40):
                mid_a = 0.5 * (lo_a + hi_a)
                cand = (1.0 - mid_a) * w + mid_a * safe_anchor
                cand_vol = float(np.sqrt(max(0.0, float(cand @ cov @ cand))))
                if cand_vol <= vol_ceiling:
                    hi_a = mid_a
                else:
                    lo_a = mid_a
            w = self._project_capped_simplex((1.0 - hi_a) * w + hi_a * safe_anchor, lower, upper)

        # Quantize to 4 decimal places while preserving sum == 1.0000 exactly
        weights_dec = {asset_order[i]: q_pct(max(lower[i], min(upper[i], float(w[i])))) for i in range(4)}
        diff = Decimal("1.0000") - sum(weights_dec.values())
        if diff != Decimal("0.0000"):
            # Absorb rounding residual into CASH if within bounds, else largest non-restricted asset
            cand_cash = weights_dec[AssetClass.CASH] + diff
            if client.liquidity_requirement_pct <= cand_cash <= client.max_cash_pct:
                weights_dec[AssetClass.CASH] = cand_cash
            else:
                for asset in (AssetClass.FIXED_INCOME, AssetClass.EQUITY, AssetClass.ALTERNATIVE):
                    if asset.value not in restricted:
                        weights_dec[asset] = weights_dec[asset] + diff
                        break

        self._timed_record(
            start,
            success=True,
            summary={
                "client_id": client.client_id,
                "regime": market.regime.value,
                "target": {k.value: float(v) for k, v in weights_dec.items()},
            },
        )
        return weights_dec

    def generate_rebalance_trades(
        self,
        client: ClientORM,
        snapshot: PortfolioSnapshot,
        market: MarketConditionSnapshot,
        rebalance_threshold: float | None = None,
        simulation_id: str | None = None,
        month_index: int | None = None,
    ) -> Tuple[Dict[AssetClass, Decimal], List[TradeProposeRequest]]:
        """Compute target allocations and convert material drifts into SELL-first, BUY-second trade proposals."""
        threshold = self.rebalance_threshold if rebalance_threshold is None else rebalance_threshold
        targets = self.compute_target_weights(client, snapshot.allocations, market)

        total_val = snapshot.total_value
        if total_val <= ZERO:
            return targets, []

        policy_trim_sells: List[TradeProposeRequest] = []
        normal_sells: List[TradeProposeRequest] = []
        buys: List[TradeProposeRequest] = []
        projected_cash = snapshot.cash_balance
        fee_rate = Decimal(self.transaction_cost_bps) / Decimal("10000")

        max_alloc_map = {
            AssetClass.EQUITY: client.max_equity_pct,
            AssetClass.FIXED_INCOME: client.max_fixed_income_pct,
            AssetClass.ALTERNATIVE: client.max_alternative_pct,
        }

        # First pass: determine SELL orders, prioritizing policy-cap trims before normal MVO rebalances
        for asset in TRADEABLE_ASSETS:
            cur_w = float(snapshot.allocations.get(asset, ZERO))
            tgt_w = float(targets[asset])
            drift = tgt_w - cur_w
            over_policy_cap = cur_w > float(max_alloc_map[asset])
            held_qty = snapshot.holdings[asset].quantity
            price = q_price(market.prices[asset])
            if price <= ZERO:
                continue

            if (drift <= -threshold or over_policy_cap) and held_qty > ZERO:
                eff_tgt = min(targets[asset], max_alloc_map[asset])
                if over_policy_cap and max_alloc_map[asset] > Decimal("0.0020"):
                    eff_tgt = min(eff_tgt, max_alloc_map[asset] - Decimal("0.0010"))
                target_val = total_val * eff_tgt
                cur_val = snapshot.holdings[asset].market_value
                sell_val = max(ZERO, cur_val - target_val)
                qty = min(held_qty, q_qty(sell_val / price))
                if qty > Decimal("0.000100"):
                    notional = q_money(qty * price)
                    cost = q_money(notional * fee_rate)
                    projected_cash = q_money(projected_cash + notional - cost)
                    tx_id = (
                        f"{simulation_id}-M{month_index}-{client.client_id}-SELL-{asset.value}"
                        if simulation_id is not None and month_index is not None
                        else f"TRD-{uuid.uuid4().hex[:12].upper()}"
                    )
                    order = TradeProposeRequest(
                        tx_id=tx_id,
                        client_id=client.client_id,
                        action=TradeAction.SELL,
                        asset_class=asset,
                        quantity=qty,
                        rationale=f"MVO rebalance trim {asset.value} ({cur_w:.1%} -> {float(eff_tgt):.1%}) under {market.regime.value}",
                    )
                    if over_policy_cap:
                        policy_trim_sells.append(order)
                    else:
                        normal_sells.append(order)

        # Second pass: determine BUY orders respecting liquidity floor and post-fee allocation caps
        fee_cushion = total_val * fee_rate * Decimal("2")
        effective_total = max(ZERO, total_val - fee_cushion)
        min_cash_reserve = q_money(total_val * client.liquidity_requirement_pct)
        investable_cash = max(ZERO, q_money(projected_cash - min_cash_reserve))

        raw_buy_needs: List[Tuple[AssetClass, Decimal, float, float]] = []
        for asset in TRADEABLE_ASSETS:
            cur_w = float(snapshot.allocations.get(asset, ZERO))
            tgt_w = float(targets[asset])
            drift = tgt_w - cur_w
            if drift >= threshold:
                capped_target_val = min(effective_total * targets[asset], effective_total * max_alloc_map[asset])
                cur_val = snapshot.holdings[asset].market_value
                buy_val = max(ZERO, capped_target_val - cur_val)
                if buy_val > Decimal("10.00"):
                    raw_buy_needs.append((asset, buy_val, cur_w, tgt_w))

        total_buy_demand = sum((x[1] for x in raw_buy_needs), ZERO)
        scale = Decimal("1.0")
        if total_buy_demand > ZERO:
            max_notional_affordable = q_money(investable_cash / (Decimal("1.0") + fee_rate))
            if total_buy_demand > max_notional_affordable:
                scale = max_notional_affordable / total_buy_demand

        for asset, buy_val, cur_w, tgt_w in raw_buy_needs:
            price = q_price(market.prices[asset])
            if price <= ZERO:
                continue
            allocated_notional = q_money(buy_val * scale)
            qty = q_qty(allocated_notional / price)
            if qty > Decimal("0.000100"):
                tx_id = (
                    f"{simulation_id}-M{month_index}-{client.client_id}-BUY-{asset.value}"
                    if simulation_id is not None and month_index is not None
                    else f"TRD-{uuid.uuid4().hex[:12].upper()}"
                )
                buys.append(
                    TradeProposeRequest(
                        tx_id=tx_id,
                        client_id=client.client_id,
                        action=TradeAction.BUY,
                        asset_class=asset,
                        quantity=qty,
                        rationale=f"MVO rebalance allocate {asset.value} ({cur_w:.1%} -> {tgt_w:.1%}) under {market.regime.value}",
                    )
                )

        return targets, policy_trim_sells + normal_sells + buys
