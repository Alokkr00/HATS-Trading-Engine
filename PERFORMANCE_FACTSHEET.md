# 📊 H.A.T.S Quantitative Strategy Factsheet & Transparency Report
**Last Updated:** `2026-12-12 11:11 UTC` | **Engine Version:** `v1.3.0-institutional`  
**Execution Environment:** Alpaca Paper Trading API (`ALPACA_PAPER=1`)  

---

## 🎯 Executive Summary & Verification Methodology
To ensure statistical credibility and eliminate overfitting, all strategies in H.A.T.S are audited under:
1. **Purged & Embargoed Walk-Forward Cross-Validation**: 252-day rolling training windows with a strict 5-day post-split embargo buffer to eliminate autocorrelation and look-ahead leakage.
2. **Deflated Sharpe Ratio (DSR)**: Formulated via Bailey & López de Prado to penalize non-normal kurtosis/skewness and correct for multiple testing bias ($N=10$ parameter trials).
3. **Non-Linear Friction**: Square-root market impact ($\Delta P = \eta \sigma \sqrt{\text{Shares}/\text{ADV}}$) + bid-ask spread + exchange fees.

---

## 📈 Strategy Walk-Forward Out-of-Sample Scorecard

| Strategy Model | Benchmark Ticker | Data Source | In-Sample Sharpe | **Out-of-Sample Sharpe** | **Deflated Sharpe (DSR)** | **CVaR (95%)** | Profit Factor | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dual Momentum (Antonacci GEM)** | `SPY` | Yahoo Finance (Live 3Y) | 0.00 | **0.00** | **0.00** | -0.00% | 0.00 | 🟡 VALIDATING |
| **Volatility-Scaled Trend (AQR TSMOM)** | `QQQ` | Yahoo Finance (Live 3Y) | 0.00 | **0.00** | **0.00** | -0.00% | 0.00 | 🟡 VALIDATING |
| **Connors 2-Day RSI Pullback** | `AAPL` | Yahoo Finance (Live 3Y) | 0.25 | **-0.69** | **0.00** | -0.09% | 0.66 | 🟡 VALIDATING |
| **MACD Histogram Trend** | `SPY` | Disk Cache | 0.94 | **-1.13** | **0.00** | -0.03% | 0.33 | 🟡 VALIDATING |
| **Sector ETF Momentum Rotation** | `XLK` | Yahoo Finance (Live 3Y) | 0.00 | **0.00** | **0.00** | -0.00% | 0.00 | 🟡 VALIDATING |
| **Donchian Channel Breakout** | `NVDA` | Yahoo Finance (Live 3Y) | -0.30 | **-0.32** | **0.00** | -0.23% | 0.85 | 🟡 VALIDATING |
| **Pivot Point Intraday Reversion** | `MSFT` | Yahoo Finance (Live 3Y) | -1.11 | **-0.04** | **0.01** | -0.22% | 0.99 | 🟡 VALIDATING |

* **DSR Threshold**: A Deflated Sharpe Ratio > 0.50 indicates statistically significant edge after penalizing selection bias.
* **CVaR (95%)**: Represents the expected tail loss on the worst 5% of trading days.

---

## 🛡️ Real-Time Risk & VaR Parameter Envelope (`config/risk_defaults.yaml`)

| Risk Metric | Configured Limit | Enforcement Rule |
| :--- | :---: | :--- |
| **Max Portfolio Heat** | `10.00%` Total At-Risk Capital | Blocks new risk-increasing order generation when open stop risk >= cap |
| **Circuit Breaker Max Daily Drawdown** | `-3.00%` Portfolio NAV | Halts trading for the day (anchored to Alpaca `last_equity`) & sends Telegram alert |
| **Peak Drawdown Kill Switch** | `-10.00%` From Equity Peak | Persistent halt until manual operator reset |
| **Daily Trade Frequency Ceiling** | `20 trades / day` | Halts algorithmic execution to prevent overtrading / churn |
| **Multi-Asset TIMS Stress Margin** | `-15.00%` Worst-Case Grid | Simulates 15-point price/vol shocks; blocks stress-increasing trades |
| **AI Order Ticket Mode** | Human Sign-Off Required | Programmatic block on unauthenticated autonomous live order dispatch |

---

## 🔍 Live Broker & Audit Ledger Snapshot

| Telemetry Metric | Live Observed Value |
| :--- | :--- |
| **Alpaca Paper Account Status** | 🟢 CONNECTED (`$1,342,441.50` NAV, `5` open positions) |
| **Recent Order Audit (Last 100)** | `34` filled / `74` total (`45.9%` completion rate) |
| **Persistent Ledger Backend** | `sqlite` (`0` immutable transaction records) |

---

## 📥 Live Portfolio Telemetry & Trade Logs
* Live Paper Portfolio Report & Equity Curve Chart: [reports/PORTFOLIO_REPORT.md](reports/PORTFOLIO_REPORT.md)
* Machine-Readable Snapshot: [reports/portfolio_snapshot.json](reports/portfolio_snapshot.json)
* Web Dashboard Live Telemetry: [https://hats-ae7x.onrender.com](https://hats-ae7x.onrender.com)
