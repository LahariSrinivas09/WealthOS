"""Reproducible 24-month multi-regime market simulator across 4 asset classes."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Tuple
import numpy as np

from backend.src.core.decimal_utils import q_price
from backend.src.models.domain import AssetClass, MarketConditionSnapshot, MarketRegime, TRADEABLE_ASSETS


REGIME_PARAMS: Dict[MarketRegime, Dict[str, object]] = {
    MarketRegime.BULL: {
        "mu_annual": {
            AssetClass.EQUITY: 0.16,
            AssetClass.FIXED_INCOME: 0.045,
            AssetClass.CASH: 0.035,
            AssetClass.ALTERNATIVE: 0.11,
        },
        "vol_annual": {
            AssetClass.EQUITY: 0.12,
            AssetClass.FIXED_INCOME: 0.045,
            AssetClass.CASH: 0.003,
            AssetClass.ALTERNATIVE: 0.10,
        },
        "corr": [
            [1.0, 0.10, 0.40],
            [0.10, 1.0, 0.15],
            [0.40, 0.15, 1.0],
        ],
        "shock_jump": {AssetClass.EQUITY: 0.0, AssetClass.FIXED_INCOME: 0.0, AssetClass.ALTERNATIVE: 0.0},
    },
    MarketRegime.NORMAL: {
        "mu_annual": {
            AssetClass.EQUITY: 0.095,
            AssetClass.FIXED_INCOME: 0.048,
            AssetClass.CASH: 0.035,
            AssetClass.ALTERNATIVE: 0.08,
        },
        "vol_annual": {
            AssetClass.EQUITY: 0.15,
            AssetClass.FIXED_INCOME: 0.055,
            AssetClass.CASH: 0.004,
            AssetClass.ALTERNATIVE: 0.12,
        },
        "corr": [
            [1.0, 0.05, 0.45],
            [0.05, 1.0, 0.15],
            [0.45, 0.15, 1.0],
        ],
        "shock_jump": {AssetClass.EQUITY: 0.0, AssetClass.FIXED_INCOME: 0.0, AssetClass.ALTERNATIVE: 0.0},
    },
    MarketRegime.BEAR: {
        "mu_annual": {
            AssetClass.EQUITY: -0.14,
            AssetClass.FIXED_INCOME: 0.065,
            AssetClass.CASH: 0.040,
            AssetClass.ALTERNATIVE: -0.05,
        },
        "vol_annual": {
            AssetClass.EQUITY: 0.24,
            AssetClass.FIXED_INCOME: 0.075,
            AssetClass.CASH: 0.005,
            AssetClass.ALTERNATIVE: 0.18,
        },
        "corr": [
            [1.0, -0.25, 0.55],
            [-0.25, 1.0, 0.05],
            [0.55, 0.05, 1.0],
        ],
        "shock_jump": {AssetClass.EQUITY: 0.0, AssetClass.FIXED_INCOME: 0.0, AssetClass.ALTERNATIVE: 0.0},
    },
    MarketRegime.HIGH_VOLATILITY: {
        "mu_annual": {
            AssetClass.EQUITY: 0.02,
            AssetClass.FIXED_INCOME: 0.040,
            AssetClass.CASH: 0.042,
            AssetClass.ALTERNATIVE: 0.03,
        },
        "vol_annual": {
            AssetClass.EQUITY: 0.30,
            AssetClass.FIXED_INCOME: 0.095,
            AssetClass.CASH: 0.006,
            AssetClass.ALTERNATIVE: 0.24,
        },
        "corr": [
            [1.0, -0.15, 0.60],
            [-0.15, 1.0, 0.10],
            [0.60, 0.10, 1.0],
        ],
        "shock_jump": {AssetClass.EQUITY: 0.0, AssetClass.FIXED_INCOME: 0.0, AssetClass.ALTERNATIVE: 0.0},
    },
    MarketRegime.SHOCK: {
        "mu_annual": {
            AssetClass.EQUITY: -0.20,
            AssetClass.FIXED_INCOME: 0.07,
            AssetClass.CASH: 0.042,
            AssetClass.ALTERNATIVE: -0.12,
        },
        "vol_annual": {
            AssetClass.EQUITY: 0.36,
            AssetClass.FIXED_INCOME: 0.10,
            AssetClass.CASH: 0.005,
            AssetClass.ALTERNATIVE: 0.28,
        },
        "corr": [
            [1.0, -0.35, 0.70],
            [-0.35, 1.0, -0.05],
            [0.70, -0.05, 1.0],
        ],
        "shock_jump": {
            AssetClass.EQUITY: -0.11,
            AssetClass.FIXED_INCOME: 0.015,
            AssetClass.ALTERNATIVE: -0.07,
        },
    },
}


class MarketSimulator:
    """Deterministic, seeded multi-regime market environment generator."""

    def __init__(self, seed: int = 42, months: int = 24) -> None:
        self.seed = seed
        self.months = months

    def _build_regime_schedule(self, rng: np.random.Generator) -> List[MarketRegime]:
        """Build a regime sequence covering Bull, Bear, High Vol, Normal, and Sudden Shock."""
        schedule: List[MarketRegime] = [MarketRegime.NORMAL]  # month 0 baseline

        if self.months < 6:
            choices = [MarketRegime.BULL, MarketRegime.NORMAL, MarketRegime.HIGH_VOLATILITY, MarketRegime.SHOCK, MarketRegime.BEAR]
            for i in range(1, self.months + 1):
                schedule.append(choices[(i - 1) % len(choices)])
            return schedule

        # Seeded regime windows over the horizon so every 24-month run tests all market conditions
        shock_month = int(rng.integers(low=max(5, self.months // 3), high=max(6, (2 * self.months) // 3)))
        bear_start = max(2, shock_month - 2)
        bear_end = min(self.months, shock_month + 2)
        hv_start = min(self.months - 2, bear_end + 1)
        hv_end = min(self.months, hv_start + 2)

        for m in range(1, self.months + 1):
            if m == shock_month:
                schedule.append(MarketRegime.SHOCK)
            elif bear_start <= m <= bear_end:
                schedule.append(MarketRegime.BEAR)
            elif hv_start <= m <= hv_end:
                schedule.append(MarketRegime.HIGH_VOLATILITY)
            elif m < bear_start:
                schedule.append(MarketRegime.BULL if m % 3 != 0 else MarketRegime.NORMAL)
            else:
                schedule.append(MarketRegime.BULL if (m - hv_end) >= 2 else MarketRegime.NORMAL)

        return schedule

    @staticmethod
    def _compute_covariance(regime: MarketRegime, realized_vol_scale: float = 1.0) -> List[List[float]]:
        params = REGIME_PARAMS[regime]
        vols = params["vol_annual"]
        corr = np.array(params["corr"], dtype=float)
        sigma_vec = np.array([vols[a] * realized_vol_scale for a in TRADEABLE_ASSETS], dtype=float)
        cov = np.outer(sigma_vec, sigma_vec) * corr
        return cov.tolist()

    def generate(self, base_date: datetime | None = None) -> List[MarketConditionSnapshot]:
        """Generate reproducible monthly MarketConditionSnapshots from month 0 to self.months."""
        rng = np.random.default_rng(self.seed)
        start_dt = base_date or datetime(2025, 1, 1, tzinfo=timezone.utc)
        schedule = self._build_regime_schedule(rng)

        prices: Dict[AssetClass, Decimal] = {
            AssetClass.EQUITY: Decimal("100.0000"),
            AssetClass.FIXED_INCOME: Decimal("100.0000"),
            AssetClass.CASH: Decimal("100.0000"),
            AssetClass.ALTERNATIVE: Decimal("100.0000"),
        }
        return_history: Dict[AssetClass, List[float]] = {a: [] for a in AssetClass}
        equity_peak = 100.0

        snapshots: List[MarketConditionSnapshot] = []

        # Month 0 baseline snapshot
        base_regime = MarketRegime.NORMAL
        base_params = REGIME_PARAMS[base_regime]
        snapshots.append(
            MarketConditionSnapshot(
                month_index=0,
                timestamp=start_dt,
                regime=base_regime,
                prices=dict(prices),
                monthly_returns={a: 0.0 for a in AssetClass},
                annualized_volatility={a: float(base_params["vol_annual"][a]) for a in AssetClass},
                trend_signals={a: 0.0 for a in AssetClass},
                stress_index=0.10,
                covariance_matrix=self._compute_covariance(base_regime),
                expected_returns={a: float(base_params["mu_annual"][a]) for a in AssetClass},
            )
        )

        dt = 1.0 / 12.0
        for m in range(1, self.months + 1):
            regime = schedule[m]
            params = REGIME_PARAMS[regime]
            mu_annual = params["mu_annual"]
            vol_annual = params["vol_annual"]
            corr = np.array(params["corr"], dtype=float)
            jumps = params["shock_jump"]

            chol = np.linalg.cholesky(corr)
            z = rng.standard_normal(len(TRADEABLE_ASSETS))
            correlated_z = chol @ z

            monthly_rets: Dict[AssetClass, float] = {}
            for idx, asset in enumerate(TRADEABLE_ASSETS):
                mu = float(mu_annual[asset])
                sigma = float(vol_annual[asset])
                jump = float(jumps.get(asset, 0.0))
                # Geometric Brownian Motion step + deterministic jump under SHOCK
                log_ret = (mu - 0.5 * sigma * sigma) * dt + sigma * np.sqrt(dt) * correlated_z[idx] + jump
                simple_ret = float(np.exp(log_ret) - 1.0)
                monthly_rets[asset] = simple_ret
                return_history[asset].append(simple_ret)
                new_price = float(prices[asset]) * (1.0 + simple_ret)
                prices[asset] = q_price(max(new_price, 1.0))

            # Cash risk-free yield
            cash_mu = float(mu_annual[AssetClass.CASH])
            cash_sigma = float(vol_annual[AssetClass.CASH])
            cash_ret = max(0.0005, cash_mu * dt + cash_sigma * np.sqrt(dt) * float(rng.standard_normal()))
            monthly_rets[AssetClass.CASH] = cash_ret
            return_history[AssetClass.CASH].append(cash_ret)
            prices[AssetClass.CASH] = q_price(float(prices[AssetClass.CASH]) * (1.0 + cash_ret))

            # Rolling volatility and 3-month momentum signals
            ann_vols: Dict[AssetClass, float] = {}
            trends: Dict[AssetClass, float] = {}
            for asset in AssetClass:
                hist = return_history[asset]
                window = hist[-6:]
                if len(window) >= 3:
                    sample_std = float(np.std(window, ddof=1))
                    # Blend regime prior with realized sample vol for stability
                    ann_vols[asset] = round(0.5 * float(vol_annual[asset]) + 0.5 * sample_std * np.sqrt(12.0), 4)
                else:
                    ann_vols[asset] = float(vol_annual[asset])
                mom_win = hist[-3:]
                trends[asset] = round(float(np.prod([1.0 + r for r in mom_win]) - 1.0), 4)

            eq_px = float(prices[AssetClass.EQUITY])
            equity_peak = max(equity_peak, eq_px)
            eq_dd = max(0.0, (equity_peak - eq_px) / equity_peak)
            vol_ratio = ann_vols[AssetClass.EQUITY] / 0.35
            regime_stress = {
                MarketRegime.BULL: 0.08,
                MarketRegime.NORMAL: 0.18,
                MarketRegime.BEAR: 0.58,
                MarketRegime.HIGH_VOLATILITY: 0.72,
                MarketRegime.SHOCK: 0.95,
            }[regime]
            stress_idx = round(min(1.0, 0.55 * regime_stress + 0.25 * vol_ratio + 0.20 * min(1.0, eq_dd / 0.25)), 4)

            # Expected annual returns blend strategic anchor with tactical trend signal (bounded)
            exp_rets: Dict[AssetClass, float] = {}
            for asset in AssetClass:
                base_mu = float(REGIME_PARAMS[MarketRegime.NORMAL]["mu_annual"][asset])
                tactical_adj = float(np.clip(trends[asset] * 0.35, -0.06, 0.06))
                stress_penalty = -0.05 * stress_idx if asset in (AssetClass.EQUITY, AssetClass.ALTERNATIVE) else 0.015 * stress_idx
                exp_rets[asset] = round(base_mu + tactical_adj + stress_penalty, 4)

            cov_matrix = self._compute_covariance(regime)
            ts = start_dt + timedelta(days=30 * m)

            snapshots.append(
                MarketConditionSnapshot(
                    month_index=m,
                    timestamp=ts,
                    regime=regime,
                    prices=dict(prices),
                    monthly_returns=monthly_rets,
                    annualized_volatility=ann_vols,
                    trend_signals=trends,
                    stress_index=stress_idx,
                    covariance_matrix=cov_matrix,
                    expected_returns=exp_rets,
                )
            )

        return snapshots
