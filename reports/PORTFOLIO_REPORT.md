# H.A.T.S Live Paper Portfolio Report

**Last Synced:** `2026-12-18 00:39 UTC` | **Broker:** `Alpaca Paper API` | **Database Backend:** `sqlite`

> All figures below are queried directly from the Alpaca Paper Trading API (`get_account`, `get_all_positions`, `get_portfolio_history`, `get_orders`). Nothing in this report is hardcoded or synthetic.

---

## 1. Account & Performance Telemetry

| Metric | Live Paper Value |
| :--- | :--- |
| **Net Account Equity** | **$1,302,010.82** |
| **Cash Balance** | $3,131,642.41 |
| **Buying Power** | $1,975,554.47 |
| **Window Return (64 trading days)** | **+33.63%** |
| **Annualized Sharpe Ratio (Window)** | **4.12** |
| **Max Drawdown (Window)** | **-7.34%** |
| **Daily Equity Win Rate** | 59.4% |
| **Recent Order Fill Rate** | 34 filled / 74 total (45.9%) |

![H.A.T.S Live Equity Curve](equity_curve.png)


---

## 2. Open Broker Positions (5)

| Symbol | Side | Qty | Avg Entry | Current Price | Market Value | Unrealized P&L |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `MSFT` | SHORT | -1,236 | $544.29 | $439.01 | $-542,616.36 | +$130,121.71 |
| `PLTR` | SHORT | -1,767 | $192.41 | $193.00 | $-341,031.00 | -$1,043.27 |
| `XLE` | SHORT | -9,174 | $67.88 | $58.91 | $-540,440.34 | +$82,331.58 |
| `XLRE` | SHORT | -18,904 | $43.06 | $44.31 | $-837,598.43 | -$23,592.19 |
| `XLV` | LONG | 2,427 | $167.75 | $178.02 | $432,054.54 | +$24,931.35 |

---

## 3. Recent Executed Fills (Alpaca Ledger)

| Timestamp (UTC) | Symbol | Side | Filled Qty | Avg Fill Price | Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `2026-10-19 19:30:17` | `SPY` | SELL | 129 | $768.05 | `FILLED` |
| `2026-10-16 17:19:39` | `XLE` | SELL | 4,587 | $67.88 | `FILLED` |
| `2026-10-16 17:17:13` | `XLE` | SELL | 4,587 | $67.89 | `FILLED` |
| `2026-10-16 17:17:08` | `XLE` | SELL | 4,587 | $67.89 | `FILLED` |
| `2026-10-15 18:37:33` | `XLU` | SELL | 2,695 | $41.72 | `FILLED` |
| `2026-10-13 19:51:35` | `MSFT` | SELL | 618 | $544.19 | `FILLED` |
| `2026-10-13 19:49:29` | `MSFT` | SELL | 618 | $544.38 | `FILLED` |
| `2026-10-13 19:49:22` | `MSFT` | SELL | 618 | $544.47 | `FILLED` |
| `2026-10-06 18:56:25` | `PLTR` | SELL | 1,767 | $192.41 | `FILLED` |
| `2026-10-06 18:55:11` | `PLTR` | SELL | 1,767 | $192.39 | `FILLED` |
| `2026-09-29 13:34:02` | `MSFT` | BUY | 206 | $507.08 | `FILLED` |
| `2026-09-29 13:32:32` | `MSFT` | BUY | 206 | $508.73 | `FILLED` |
| `2026-09-29 13:32:37` | `XLU` | BUY | 2,695 | $39.11 | `FILLED` |
| `2026-09-29 13:32:57` | `MSFT` | BUY | 206 | $507.72 | `FILLED` |
| `2026-09-17 18:05:35` | `XLRE` | SELL | 9,452 | $43.06 | `FILLED` |

---

## 4. Active Risk Envelope (`config/risk_defaults.yaml`)

* **Max Portfolio Heat**: `10.00%`
* **Daily Loss Circuit Breaker**: `-3.00%`
* **Peak Drawdown Kill Switch**: `-10.00%`
* **DB Persistent Audit Records**: `0` transactions, `0` decision logs
