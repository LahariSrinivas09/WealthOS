# WealthOS — Autonomous Multi-Agent Portfolio Management & Risk Intelligence Platform

WealthOS is an autonomous, multi-agent wealth management system built for **VIT × Yubi Engineering Campus Challenge (Problem Statement 5)**. It manages **50 isolated client accounts** over a **24-month multi-regime market horizon** with **zero compliance breaches** and **zero unsuitable executed trades**.

---

## 1. Problem Statement

Multi-client portfolio management requires reconciling competing objectives:
1. Managing 50 distinct mandates (capital, risk tolerance, objectives, horizon, allocation caps, asset restrictions, liquidity floors).
2. Adapting allocations continuously across bull, bear, high-volatility, and sudden shock market regimes.
3. Guaranteeing pre-trade compliance and risk-ceiling enforcement independent of strategy recommendations.
4. Preserving exact monetary accounting (`Decimal`), account isolation, concurrency safety, idempotency, and full auditability.

---

## 2. System Architecture

WealthOS separates **quantitative decision generation** from **deterministic compliance and atomic execution**:

```text
                  +--------------------------------------+
                  |       MultiAgentOrchestrator         |
                  |   (ThreadPoolExecutor + RLock Gate)  |
                  +------------------+-------------------+
                                     |
         +---------------------------+---------------------------+
         v                           v                           v
+------------------+       +-------------------+       +-------------------+
|     Agent 1      |       |      Agent 2      |       |      Agent 4      |
| Client Profiling |       |Market Intelligence|       |  Risk Management  |
+--------+---------+       +---------+---------+       +---------+---------+
         |                           |                           |
         +---------------------------+---------------------------+
                                     |
                                     v
                  +--------------------------------------+
                  |  Agent 3: Portfolio Strategy Engine  |
                  |  (Constrained MVO + KKT Projection)  |
                  +------------------+-------------------+
                                     | Proposed Trades
                                     v
                  +--------------------------------------+
                  |  Agent 5: Deterministic Compliance   | <-- Mandatory Gate
                  |  (7 Rules + SHA-256 Payload Hash)    |     (No Bypass)
                  +------------------+-------------------+
                                     | Approved Decision
                                     v
                  +--------------------------------------+
                  |    Agent 6: Atomic Execution Agent   |
                  |  (Idempotency + Savepoint Rollback)  |
                  +------------------+-------------------+
                                     |
                                     v
                  +--------------------------------------+
                  |     Portfolio Accounting Core        |
                  |  (Decimal Precision + Audit Trail)   |
                  +--------------------------------------+
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for mathematical formulations (Constrained MVO, KKT projection, Parametric VaR, Sharpe Ratio, and Max Drawdown).

---

## 3. Technology Stack

- **Backend:** Python 3.11 / 3.13, FastAPI, Pydantic v2, SQLAlchemy, NumPy, Pandas
- **Database:** PostgreSQL (Docker production compose) / SQLite WAL fallback (local execution)
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons
- **Testing & Benchmarking:** Pytest, HTTPX, `psutil`
- **Deployment:** Docker & Docker Compose (`docker compose up --build`), plus native `run.ps1` / `run.sh`

---

## 4. Installation & One-Command Execution

### Prerequisites
- **Local execution (Option B):** Python `3.11`–`3.13`, Node.js `20+`, and npm `10+`
- **Containerized execution (Option A, optional):** Docker & Docker Compose

### Option A: Docker Compose (Preferred)
```bash
cp .env.example .env
docker compose up --build
```
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- React Terminal Dashboard: `http://localhost:3000`
- PostgreSQL runs on port `5432`; on first startup the backend automatically initializes all 50 accounts and runs the 24-month seeded simulation (`seed=42`).

### Option B: Local One-Command Execution (Without Docker)
- **Windows (PowerShell):**
  ```powershell
  .\run.ps1
  ```
  If Windows PowerShell blocks script execution due to execution policy restrictions, run:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\run.ps1
  ```
- **Linux / macOS:**
  ```bash
  chmod +x run.sh && ./run.sh
  ```
This creates `.venv`, installs pinned dependencies from `requirements.txt` and `frontend/package-lock.json` (`npm ci`), runs the 50-account 24-month sample simulation (`simulation/runner.py`), and launches FastAPI (`:8000`) + Vite React UI (`:5173`).

> **Database Note (Local vs. Docker):** Local execution defaults to SQLite (`sqlite:///./data/wealthos.db`) with no external database required. To point a local non-Docker run at PostgreSQL instead of SQLite, you must separately install the PostgreSQL driver (`psycopg2-binary`), which is installed by the `Dockerfile` for containers but is not included in `requirements.txt`.

---

## 5. REST API Reference

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

| Domain | Endpoints |
|---|---|
| **Client Management** | `POST /api/clients`, `GET /api/clients`, `GET /api/clients/{client_id}` |
| **Portfolio Management** | `GET /api/portfolios`, `GET /api/portfolios/{client_id}`, `GET /api/portfolios/{client_id}/performance` |
| **Market Data** | `GET /api/market`, `GET /api/market/history` |
| **Trading** | `POST /api/trades/propose`, `POST /api/trades/execute`, `GET /api/trades` |
| **Compliance** | `POST /api/compliance/validate`, `GET /api/compliance/violations`, `GET /api/compliance/decisions`, `GET /api/compliance/audit` |
| **Simulation** | `POST /api/simulation/run`, `GET /api/simulation`, `GET /api/simulation/{simulation_id}` |
| **Analytics & Agents** | `GET /api/analytics/overview`, `GET /api/analytics/risk`, `GET /api/analytics/performance`, `GET /api/agents/status` |

---

## 6. Automated Testing

Run the complete Pytest suite (Unit, Integration, Critical Invariants 1–10, Stress, and Adversarial tests):

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\pytest.exe
  ```
- **Linux / macOS:**
  ```bash
  ./.venv/bin/pytest
  ```

---

## 7. Simulation & Benchmark Execution

Run standalone 50-account 24-month simulation:
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\python.exe simulation\runner.py --seed 42 --months 24 --clients 50
  ```
- **Linux / macOS:**
  ```bash
  ./.venv/bin/python simulation/runner.py --seed 42 --months 24 --clients 50
  ```

Run automated performance benchmark suite:
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\python.exe benchmarks\benchmark_suite.py
  ```
- **Linux / macOS:**
  ```bash
  ./.venv/bin/python benchmarks/benchmark_suite.py
  ```

Outputs are persisted to `data/simulation_report.json` and `data/benchmark_report.json`.

---

## 8. Verified Sample Outputs

### 50-Account 24-Month Simulation (`seed=42`)
- **Initial AUM:** `$90,390,000.00`
- **Final AUM:** `$104,812,032.99`
- **Aggregate Return:** `+15.9553%`
- **Average Sharpe Ratio:** `1.0019`
- **Worst Max Drawdown:** `3.3452%`
- **Trades Proposed / Executed / Rejected:** `1,781 / 1,781 / 0`
- **Compliance Breaches Executed (DB-verified):** `0`
- **Failed Account Operations:** `0`
- **Total Transaction Costs:** `$311,953.55`
- **Simulation-Only Runtime (`simulation/runner.py`):** `26.5651 s` standalone final run (`30.9407 s` during one-command `run.ps1`; earlier baseline `55.1427 s` — wall-clock runtime varies across runs and host environments)
- **One-Command End-to-End Execution (`.\run.ps1`):** `47.22 s` (includes simulation, FastAPI + Vite server startup, HTTP probes, and teardown)
- **Automated Pytest Suite (`pytest -v`):** `40/40` passed in `63.37 s`

### Performance Benchmarks (`benchmarks/benchmark_suite.py` — Separate Isolated Run)
*(Wall-clock latency and throughput vary across runs and host load; benchmark-suite simulation timing is measured separately from standalone `simulation/runner.py` and `.\run.ps1` end-to-end execution.)*

| Metric | Measured Result |
|---|---|
| 50-Client × 24-Month Simulation (isolated benchmark pass) | `53.28 s` (`33.43` TPS) |
| Concurrent 50 Accounts (1 Month, Normal / Stress) | `4,864.97 ms` / `4,854.45 ms` |
| Compliance Validation — Normal (Avg / Median / P95 / P99) | `3.41 ms` / `3.20 ms` / `4.88 ms` / `5.53 ms` |
| Compliance Validation — Stress (Avg / Median / P95 / P99) | `3.26 ms` / `3.11 ms` / `4.74 ms` / `5.16 ms` |
| Direct Execution Engine (Avg / Median / P95 / Throughput) | `21.16 ms` / `19.59 ms` / `38.14 ms` / `47.25` TPS |
| `POST /api/compliance/validate` (Avg / P95 / P99) | `24.61 ms` / `36.99 ms` / `45.22 ms` |
| `GET /api/portfolios` (Avg / P95 / P99) | `169.89 ms` / `262.68 ms` / `306.22 ms` |
| `GET /api/analytics/overview` (Avg / P95 / P99) | `248.79 ms` / `395.82 ms` / `437.13 ms` |
| Process RSS Memory Delta | `+27.87 MB` (`83.38 MB` → `111.25 MB`) |
