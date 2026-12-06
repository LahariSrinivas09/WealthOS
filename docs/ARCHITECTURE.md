# WealthOS Technical Architecture & Mathematical Specification

## 1. Multi-Agent System Architecture

WealthOS separates **quantitative decision proposals** from **deterministic compliance and atomic execution**.

```text
                  +-----------------------------+
                  |   MultiAgentOrchestrator    |
                  |  (ThreadPoolExecutor + Lock)|
                  +--------------+--------------+
                                 |
      +--------------------------+--------------------------+
      v                          v                          v
+------------+           +---------------+          +---------------+
|  Agent 1   |           |    Agent 2    |          |    Agent 4    |
|  Client    |           |    Market     |          |     Risk      |
| Profiling  |           | Intelligence  |          |  Management   |
+-----+------+           +-------+-------+          +-------+-------+
      |                          |                          |
      +--------------------------+--------------------------+
                                 |
                                 v
                  +-----------------------------+
                  |  Agent 3: Portfolio         |
                  |  Strategy (Constrained MVO) |
                  +--------------+--------------+
                                 | Proposed Orders
                                 v
                  +-----------------------------+
                  |  Agent 5: Deterministic     |  <-- Mandatory Gate
                  |  Compliance Engine (7 Rules)|      (Cannot Bypass)
                  +--------------+--------------+
                                 | Approved ComplianceDecision
                                 v
                  +-----------------------------+
                  |  Agent 6: Atomic Execution  |
                  |  (Idempotency + Savepoint)  |
                  +--------------+--------------+
                                 |
                                 v
                  +-----------------------------+
                  |   Portfolio Accounting DB   |
                  | (Decimal + DB Constraints)  |
                  +-----------------------------+
```

## 2. Portfolio Strategy Mathematical Formulation (Agent 3)

### Decision Variables
Let $w = [w_{\text{EQ}}, w_{\text{FI}}, w_{\text{ALT}}, w_{\text{CASH}}]^T \in \mathbb{R}^4$ represent target portfolio weights across the four asset classes.

### Objective Function
WealthOS solves a **Constrained Mean-Variance Optimization (MVO) problem with L2 Turnover Regularization**:

$$\max_{w} \; \mu^T w - \frac{\lambda}{2} w^T \Sigma w - \gamma \|w - w_{\text{cur}}\|_2^2$$

where:
- $\mu \in \mathbb{R}^4$ is the expected annualized return vector from `MarketIntelligenceAgent`.
- $\Sigma \in \mathbb{R}^{4 \times 4}$ is the regime-conditioned annualized covariance matrix.
- $\lambda = \lambda_{\text{tier}} \cdot f_{\text{horizon}} \cdot (1 + 1.25 \cdot \text{stress\_index})$ is the dynamic risk-aversion coefficient.
- $\gamma = \max(0.015, 0.02 + 15 \cdot \text{fee\_rate})$ penalizes unnecessary portfolio churn proportional to transaction costs (`10 bps`).

### Constraints & Solver
Subject to $\sum_{i=1}^4 w_i = 1$, $0 \le w_i \le u_i$ (with $u_i = 0$ for restricted assets), $w_{\text{CASH}} \ge w_{\text{CASH}}^{\min}$, and $\sqrt{w^T \Sigma w} \le \sigma_{\max}^{\text{client}}$, solved via projected gradient ascent with exact $O(n \log n)$ KKT piecewise-linear breakpoint projection and bisection toward a minimum-variance anchor.

## 3. Compliance Gate Rules & Exceptions (Agent 5)

`ComplianceAgent.validate_trade` enforces **7 deterministic rules** immediately prior to execution:
1. **Client Profile Isolation (`CLIENT_PROFILE_ISOLATION`)**: Client profile and portfolio must exist.
2. **Asset & Quantity Validity (`ASSET_AND_QUANTITY_VALIDITY`)**: Tradeable asset (`EQUITY`, `FIXED_INCOME`, `ALTERNATIVE`), `quantity > 0`, and valid market price `> 0`.
3. **Investment Restrictions (`INVESTMENT_RESTRICTIONS`)**: `BUY` orders for client-restricted assets are rejected.
4. **Transaction Ownership Isolation (`TRANSACTION_OWNERSHIP_ISOLATION`)**: Rejects cross-client `tx_id` collisions and same-client payload conflicts across both `transactions` and `compliance_decisions`.
5. **Cash & Holdings Sufficiency (`CASH_AND_HOLDINGS_SUFFICIENCY`)**: `BUY` cannot exceed `cash_balance`; `SELL` cannot exceed held `quantity`.
6. **Allocation & Liquidity Limits (`ALLOCATION_AND_LIQUIDITY_LIMITS`)**: Enforces post-trade upper bounds across all four asset classes (including `max_cash_pct` and fee-shrinkage effects on `SELL`) and `liquidity_requirement_pct`.
7. **Risk Ceiling Validation (`RISK_CEILING_VALIDATION`)**: Rejects trades that push post-trade annualized volatility above `max_volatility_ceiling`.

### Risk-Reducing & Limit-Restoring Trade Exception
When a portfolio has already drifted above an allocation limit (e.g., via asset price appreciation) or above its volatility ceiling, a trade that **strictly reduces** that excessive allocation or portfolio volatility is permitted rather than blocking de-risking, even if the portfolio remains above the threshold after a partial trim.

### Payload Integrity Hashing
`ComplianceAgent.compute_payload_hash` generates a SHA-256 digest of `(tx_id, client_id, action, asset_class, quantity)`. This provides **payload-integrity identification** to bind a persisted `ComplianceDecisionORM` record to its exact parameters and detect tampering; it is **not**, by itself, an authorization or cryptographic authentication mechanism.

## 4. Concurrency Model & Database Integrity

- **In-Process Account Locking:** `AccountLockManager` maintains per-client `threading.RLock`s inside a single Python process, serializing operations on the same `client_id` while allowing parallel processing across distinct clients.
- **SQLite Write Serialization:** `sqlite_write_guard(db)` serializes SQLite write transactions (`account_lock -> sqlite_write_guard` lock order) solely when `dialect.name == "sqlite"`, preventing `database is locked` errors caused by SQLite's single-writer constraint during deferred lock upgrades.
- **PostgreSQL Behavior:** On PostgreSQL, `sqlite_write_guard` is a no-op so multi-account writes proceed concurrently using PostgreSQL MVCC (note: PostgreSQL execution has not been empirically benchmarked in this local environment).
- **Multi-Process / Distributed Scope:** WealthOS implements **in-process thread-level locking only**; multi-process or distributed locking (e.g., Redis/advisory locks across separate worker processes) is not implemented.
- **Database-Level Constraints & Audit Retention:** `orm.py` enforces `NOT NULL`, `CHECK` constraints (positive quantities/prices, non-negative cash/holdings/costs, `compliance_status = 'APPROVED'`), composite foreign keys binding `transactions` to matching `(decision_id, client_id, action, asset_class, quantity, status)` and `(portfolio_id, client_id)`, `CashYieldAccrualORM` uniqueness per `(simulation_id, client_id, month_index)`, and `ondelete="RESTRICT"` to protect financial audit records from cascading deletes.

### Schema Upgrade / Recreation Procedure
If upgrading an existing local SQLite database created prior to the integrity constraint update:
1. Back up or export any needed reports from `data/`.
2. Stop running backend processes and remove the legacy `data/wealthos.db*` files.
3. Re-initialize via `simulation/runner.py` or `uvicorn backend.src.main:app`, which invokes `Base.metadata.create_all()` with the full constraint set.
