"""Centralized deterministic portfolio accounting engine using Decimal arithmetic."""

from decimal import Decimal
from typing import Dict
from sqlalchemy.orm import Session

from backend.src.core.config import get_settings
from backend.src.core.decimal_utils import (
    BPS_DIVISOR,
    ZERO,
    q_money,
    q_pct,
    q_price,
    q_qty,
)
from backend.src.core.exceptions import InsufficientCashError, InsufficientHoldingsError, PortfolioNotFoundError
from backend.src.database.orm import AssetHoldingORM, PortfolioORM
from backend.src.models.domain import (
    ALL_ASSETS,
    ASSET_TICKERS,
    AssetClass,
    HoldingState,
    PortfolioSnapshot,
    TRADEABLE_ASSETS,
)


class PortfolioEngine:
    """Deterministic portfolio valuation, BUY/SELL accounting, and snapshot builder."""

    def __init__(self, transaction_cost_bps: int | None = None) -> None:
        self.transaction_cost_bps = (
            transaction_cost_bps if transaction_cost_bps is not None else get_settings().transaction_cost_bps
        )

    def calculate_transaction_cost(self, notional: Decimal) -> Decimal:
        """Compute deterministic transaction fee in base currency."""
        return q_money((notional * Decimal(self.transaction_cost_bps)) / BPS_DIVISOR)

    def get_portfolio_orm(self, db: Session, client_id: str) -> PortfolioORM:
        portfolio = db.query(PortfolioORM).filter(PortfolioORM.client_id == client_id).first()
        if portfolio is None:
            raise PortfolioNotFoundError(f"Portfolio not found for client '{client_id}'")
        return portfolio

    def build_snapshot(
        self,
        db: Session,
        client_id: str,
        prices: Dict[AssetClass, Decimal],
    ) -> PortfolioSnapshot:
        """Compute exact point-in-time portfolio valuation and asset allocations."""
        portfolio = self.get_portfolio_orm(db, client_id)
        holdings_orm = (
            db.query(AssetHoldingORM)
            .filter(AssetHoldingORM.portfolio_id == portfolio.portfolio_id)
            .all()
        )
        holdings_by_asset = {AssetClass(h.asset_class): h for h in holdings_orm}

        holding_states: Dict[AssetClass, HoldingState] = {}
        invested_value = ZERO
        total_unrealized = ZERO

        for asset in TRADEABLE_ASSETS:
            price = q_price(prices[asset])
            h = holdings_by_asset.get(asset)
            qty = q_qty(h.quantity) if h is not None else Decimal("0.000000")
            avg_cost = q_price(h.average_cost) if h is not None else Decimal("0.0000")
            mv = q_money(qty * price)
            unrealized = q_money((price - avg_cost) * qty) if qty > ZERO else Decimal("0.00")

            invested_value = q_money(invested_value + mv)
            total_unrealized = q_money(total_unrealized + unrealized)
            holding_states[asset] = HoldingState(
                asset_class=asset,
                ticker=ASSET_TICKERS[asset],
                quantity=qty,
                average_cost=avg_cost,
                current_price=price,
                market_value=mv,
                unrealized_pnl=unrealized,
            )

        cash_balance = q_money(portfolio.cash_balance)
        total_value = q_money(cash_balance + invested_value)

        allocations: Dict[AssetClass, Decimal] = {}
        if total_value > ZERO:
            for asset in TRADEABLE_ASSETS:
                allocations[asset] = q_pct(holding_states[asset].market_value / total_value)
            allocations[AssetClass.CASH] = q_pct(cash_balance / total_value)
        else:
            for asset in ALL_ASSETS:
                allocations[asset] = Decimal("0.0000")

        return PortfolioSnapshot(
            client_id=client_id,
            cash_balance=cash_balance,
            holdings=holding_states,
            total_value=total_value,
            allocations=allocations,
            realized_pnl=q_money(portfolio.realized_pnl),
            unrealized_pnl=total_unrealized,
        )

    def apply_buy(
        self,
        db: Session,
        client_id: str,
        asset_class: AssetClass,
        quantity: Decimal,
        price: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Apply BUY accounting update inside caller's transaction boundary. Returns (notional, tx_cost)."""
        qty = q_qty(quantity)
        unit_price = q_price(price)
        notional = q_money(qty * unit_price)
        tx_cost = self.calculate_transaction_cost(notional)
        total_debit = q_money(notional + tx_cost)

        portfolio = self.get_portfolio_orm(db, client_id)
        cash_balance = q_money(portfolio.cash_balance)
        if cash_balance < total_debit:
            raise InsufficientCashError(
                f"Insufficient cash for BUY {qty} {asset_class.value}: need {total_debit}, available {cash_balance}",
                details={"required": str(total_debit), "available": str(cash_balance)},
            )

        holding = (
            db.query(AssetHoldingORM)
            .filter(
                AssetHoldingORM.portfolio_id == portfolio.portfolio_id,
                AssetHoldingORM.asset_class == asset_class.value,
            )
            .first()
        )
        if holding is None:
            holding = AssetHoldingORM(
                portfolio_id=portfolio.portfolio_id,
                client_id=client_id,
                asset_class=asset_class.value,
                ticker=ASSET_TICKERS[asset_class],
                quantity=Decimal("0.000000"),
                average_cost=Decimal("0.0000"),
            )
            db.add(holding)

        old_qty = q_qty(holding.quantity)
        old_cost = q_price(holding.average_cost)
        new_qty = q_qty(old_qty + qty)
        total_cost_basis = (old_qty * old_cost) + notional
        new_avg_cost = q_price(total_cost_basis / new_qty)

        holding.quantity = new_qty
        holding.average_cost = new_avg_cost
        portfolio.cash_balance = q_money(cash_balance - total_debit)
        portfolio.total_transaction_costs = q_money(q_money(portfolio.total_transaction_costs) + tx_cost)
        portfolio.cumulative_turnover_notional = q_money(q_money(portfolio.cumulative_turnover_notional) + notional)
        db.flush()

        return notional, tx_cost

    def apply_sell(
        self,
        db: Session,
        client_id: str,
        asset_class: AssetClass,
        quantity: Decimal,
        price: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Apply SELL accounting update inside caller's transaction boundary. Returns (notional, tx_cost)."""
        qty = q_qty(quantity)
        unit_price = q_price(price)
        notional = q_money(qty * unit_price)
        tx_cost = self.calculate_transaction_cost(notional)
        net_proceeds = q_money(notional - tx_cost)

        portfolio = self.get_portfolio_orm(db, client_id)
        holding = (
            db.query(AssetHoldingORM)
            .filter(
                AssetHoldingORM.portfolio_id == portfolio.portfolio_id,
                AssetHoldingORM.asset_class == asset_class.value,
            )
            .first()
        )
        owned_qty = q_qty(holding.quantity) if holding is not None else Decimal("0.000000")
        if owned_qty < qty:
            raise InsufficientHoldingsError(
                f"Insufficient holdings for SELL {qty} {asset_class.value}: owned {owned_qty}",
                details={"requested": str(qty), "owned": str(owned_qty)},
            )

        avg_cost = q_price(holding.average_cost)
        realized_delta = q_money((unit_price - avg_cost) * qty)
        remaining_qty = q_qty(owned_qty - qty)

        holding.quantity = remaining_qty
        if remaining_qty == ZERO:
            holding.average_cost = Decimal("0.0000")

        portfolio.cash_balance = q_money(q_money(portfolio.cash_balance) + net_proceeds)
        portfolio.realized_pnl = q_money(q_money(portfolio.realized_pnl) + realized_delta)
        portfolio.total_transaction_costs = q_money(q_money(portfolio.total_transaction_costs) + tx_cost)
        portfolio.cumulative_turnover_notional = q_money(q_money(portfolio.cumulative_turnover_notional) + notional)
        db.flush()

        return notional, tx_cost

    def accrue_cash_yield(self, db: Session, client_id: str, cash_monthly_return: float) -> Decimal:
        """Credit monthly risk-free money-market yield on cash balance."""
        portfolio = self.get_portfolio_orm(db, client_id)
        cash_bal = q_money(portfolio.cash_balance)
        if cash_bal <= ZERO or cash_monthly_return <= 0:
            return Decimal("0.00")
        interest = q_money(cash_bal * Decimal(str(cash_monthly_return)))
        portfolio.cash_balance = q_money(cash_bal + interest)
        portfolio.realized_pnl = q_money(q_money(portfolio.realized_pnl) + interest)
        return interest
