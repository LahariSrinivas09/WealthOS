"""Domain and HTTP-mappable exceptions for WealthOS."""

from typing import Optional, Dict, Any


class WealthOSError(Exception):
    """Base exception for all WealthOS domain errors."""

    status_code: int = 400
    error_code: str = "WEALTHOS_ERROR"

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ClientNotFoundError(WealthOSError):
    status_code = 404
    error_code = "CLIENT_NOT_FOUND"


class PortfolioNotFoundError(WealthOSError):
    status_code = 404
    error_code = "PORTFOLIO_NOT_FOUND"


class SimulationNotFoundError(WealthOSError):
    status_code = 404
    error_code = "SIMULATION_NOT_FOUND"


class MarketDataMissingError(WealthOSError):
    status_code = 422
    error_code = "MARKET_DATA_MISSING"


class InvalidClientProfileError(WealthOSError):
    status_code = 422
    error_code = "INVALID_CLIENT_PROFILE"


class ComplianceRejectionError(WealthOSError):
    status_code = 422
    error_code = "COMPLIANCE_REJECTED"


class InsufficientCashError(WealthOSError):
    status_code = 422
    error_code = "INSUFFICIENT_CASH"


class InsufficientHoldingsError(WealthOSError):
    status_code = 422
    error_code = "INSUFFICIENT_HOLDINGS"


class DuplicateTransactionError(WealthOSError):
    status_code = 409
    error_code = "DUPLICATE_TRANSACTION"


class AccountIsolationError(WealthOSError):
    status_code = 403
    error_code = "ACCOUNT_ISOLATION_VIOLATION"


class ComplianceBypassAttemptError(WealthOSError):
    status_code = 403
    error_code = "COMPLIANCE_BYPASS_ATTEMPT"


class UnauthorizedAccessError(WealthOSError):
    status_code = 401
    error_code = "UNAUTHORIZED"
