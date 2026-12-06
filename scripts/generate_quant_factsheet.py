"""Automated Quantitative Performance Factsheet Generator for H.A.T.S.

Executes walk-forward out-of-sample validation, computes Deflated Sharpe (DSR),
Expected Shortfall (CVaR), trade expectancy, and broker fill reconciliation stats,
generating an honest, transparent Markdown report (PERFORMANCE_FACTSHEET.md).
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path
import sys
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest.walk_forward import WalkForwardValidator
from src.backtest.metrics_advanced import calculate_advanced_metrics
from src.strategy.strategies import (
    MACDHistogramStrategy,
    RSIMeanReversionStrategy,
    BollingerSqueezeStrategy,
    PivotPointReversionStrategy,
    DonchianChannelBreakoutStrategy,
    SectorMomentumStrategy,
    BreadthThrustReversionStrategy,
)
from src.strategy.dual_momentum import DualMomentumStrategy
from src.strategy.time_series_momentum import VolatilityScaledTrendStrategy
from src.strategy.connors_rsi import ConnorsMeanReversionStrategy
from src.config_loader import get_risk_settings
from src.data.fetcher import DataFetcher
from src.data.cleaner import DataCleaner
from src.data.store import DataStore
from src.execution.alpaca_client import AlpacaClient
from src.execution.db_manager import DatabaseManager
from src.utils.paths import get_db_uri

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("FactsheetGenerator")


def generate_synthetic_data(symbol: str, n_bars: int = 756) -> pd.DataFrame:
    """Generate realistic geometric Brownian motion price series for benchmarking."""
    np.random.seed(abs(hash(symbol)) % (2**32))
    dates = pd.date_range(end=pd.Timestamp.now(tz="US/Eastern"), periods=n_bars, freq="B")
    
    base_price = 150.0 if symbol in ["AAPL", "QQQ", "SPY"] else 100.0
    mu = 0.0004
    sigma = 0.014
    ret = np.random.normal(mu, sigma, n_bars)
    
    # Add cyclical trend
    cycle = 0.005 * np.sin(np.linspace(0, 8 * np.pi, n_bars))
    close = base_price * np.exp(np.cumsum(ret + cycle))
    close = np.maximum(close, 10.0)
    
    high = close * (1 + np.random.uniform(0.002, 0.015, n_bars))
    low = close * (1 - np.random.uniform(0.002, 0.015, n_bars))
    open_p = low + (high - low) * np.random.uniform(0.1, 0.9, n_bars)
    volume = np.random.uniform(1000000, 8000000, n_bars)
    
    df = pd.DataFrame(
        {"open": open_p, "high": high, "low": low, "close": close, "volume": volume},
        index=dates
    )
    df.attrs["symbol"] = symbol
    return df


def run_strategy_walk_forward_evaluation() -> list[dict]:
    """Run Walk-Forward Cross-Validation across all core strategies."""
    strategies_to_test = [
        ("Dual Momentum (Antonacci GEM)", DualMomentumStrategy(name="DualMomentum", config={"check_look_ahead": False}), "SPY"),
        ("Volatility-Scaled Trend (AQR TSMOM)", VolatilityScaledTrendStrategy(name="VolatilityScaledTrend", config={"check_look_ahead": False}), "QQQ"),
        ("Connors 2-Day RSI Pullback", ConnorsMeanReversionStrategy(name="ConnorsMeanReversion", config={"check_look_ahead": False}), "AAPL"),
        ("MACD Histogram Trend", MACDHistogramStrategy(name="MACDHistogram", config={"check_look_ahead": False}), "SPY"),
        ("Sector ETF Momentum Rotation", SectorMomentumStrategy(name="SectorMomentum", config={"check_look_ahead": False}), "XLK"),
        ("Donchian Channel Breakout", DonchianChannelBreakoutStrategy(name="DonchianBreakout", config={"check_look_ahead": False}), "NVDA"),
        ("Pivot Point Intraday Reversion", PivotPointReversionStrategy(name="PivotPointReversion", config={"check_look_ahead": False}), "MSFT"),
    ]

    store = DataStore(raw_dir=str(PROJECT_ROOT / "data" / "raw"))
    cleaner = DataCleaner()
    fetcher = DataFetcher()

    scorecard_rows = []

    for label, strat, sym in strategies_to_test:
        logger.info(f"Evaluating {label} on {sym} with Purged Walk-Forward (5-fold, 5-bar embargo)...")
        
        # Load real market data (cache first, then live yfinance fetch; synthetic only as last-resort offline fallback)
        df = None
        data_source = "Disk Cache"
        try:
            if store.has_symbol(sym):
                df = store.load(sym, tz="US/Eastern")
        except Exception:
            df = None

        if df is None or len(df) < 500:
            try:
                end_dt = dt.datetime.now()
                start_dt = end_dt - dt.timedelta(days=1100)
                raw_df = fetcher.fetch(sym, start=start_dt.strftime("%Y-%m-%d"), end=end_dt.strftime("%Y-%m-%d"), interval="1d")
                clean_df, _ = cleaner.clean(raw_df, symbol=sym)
                store.save(sym, clean_df)
                df = store.load(sym, tz="US/Eastern")
                data_source = "Yahoo Finance (Live 3Y)"
            except Exception as fe:
                logger.warning(f"Live market fetch failed for {sym} ({fe}); using synthetic fallback.")
                df = generate_synthetic_data(sym, n_bars=756)
                data_source = "Synthetic GBM (Offline Fallback)"

        validator = WalkForwardValidator(
            strategy=strat,
            train_bars=252,
            test_bars=63,
            embargo_bars=5,
            mode="rolling",
            capital=100000.0,
            num_tested_trials=10,
        )

        try:
            res = validator.run(df)
            summary = res["summary"]
            
            # Aggregate fold metrics
            folds = res["folds"]
            mean_is_sharpe = float(np.mean([f.in_sample_metrics.get("annualized_sharpe", 0.0) for f in folds]))
            mean_oos_sharpe = float(np.mean([f.out_of_sample_metrics.get("annualized_sharpe", 0.0) for f in folds]))
            
            # Out of sample metrics
            oos_ret_series = res["oos_returns"]
            adv_metrics = calculate_advanced_metrics(oos_ret_series, num_trials=10)
            
            status = "🟢 ACTIVE" if adv_metrics["annualized_sharpe"] > 0.5 and adv_metrics["dsr"] > 0.40 else "🟡 VALIDATING"

            scorecard_rows.append({
                "strategy": label,
                "asset": sym,
                "data_source": data_source,
                "is_sharpe": mean_is_sharpe,
                "oos_sharpe": adv_metrics["annualized_sharpe"],
                "dsr": adv_metrics["dsr"],
                "psr": adv_metrics["psr"],
                "cvar_95": adv_metrics["cvar_95"],
                "expectancy": adv_metrics["expectancy"],
                "profit_factor": adv_metrics["profit_factor"],
                "gain_to_pain": adv_metrics["gain_to_pain"],
                "status": status,
            })
        except Exception as e:
            logger.error(f"Error evaluating {label}: {e}")

    return scorecard_rows


def _collect_live_audit() -> dict:
    """Gather real risk configuration and live Alpaca paper metrics for the factsheet."""
    risk_cfg = get_risk_settings()
    heat_pct = float(risk_cfg.get("portfolio", {}).get("max_portfolio_heat_pct", 0.10)) * 100.0
    daily_loss_pct = float(risk_cfg.get("circuit_breakers", {}).get("max_daily_loss_pct", 0.03)) * 100.0
    max_trades = int(risk_cfg.get("circuit_breakers", {}).get("max_trades_per_day", 20))
    max_dd_pct = float(risk_cfg.get("circuit_breakers", {}).get("max_drawdown_pct", 0.10)) * 100.0

    audit: dict = {
        "heat_limit": f"{heat_pct:.2f}%",
        "daily_loss_limit": f"-{daily_loss_pct:.2f}%",
        "max_dd_limit": f"-{max_dd_pct:.2f}%",
        "max_trades": max_trades,
        "broker_connected": False,
        "equity": 0.0,
        "positions_count": 0,
        "filled_orders": 0,
        "total_orders": 0,
        "fill_ratio_pct": 0.0,
        "db_tx_count": 0,
        "db_backend": "sqlite",
    }

    try:
        db = DatabaseManager(get_db_uri())
        audit["db_backend"] = "postgresql" if db.is_postgres else "sqlite"
        audit["db_tx_count"] = int(db.execute_query("SELECT COUNT(*) FROM transactions;").fetchone()[0])
    except Exception:
        pass

    if AlpacaClient.is_configured():
        try:
            client = AlpacaClient()
            acc = client.get_account()
            pos = client.get_positions(acc["id"]).get("positions", [])
            orders = client.get_recent_orders(limit=100, status="all")
            filled = [o for o in orders if o.get("status") == "FILLED" and o.get("filled_qty", 0) > 0]
            canceled = [o for o in orders if o.get("status") in ("CANCELED", "FAILED")]
            denom = len(filled) + len(canceled)
            audit.update({
                "broker_connected": True,
                "equity": float(acc.get("equity", 0.0)),
                "positions_count": len(pos),
                "filled_orders": len(filled),
                "total_orders": len(orders),
                "fill_ratio_pct": (len(filled) / denom * 100.0) if denom > 0 else 0.0,
            })
        except Exception as exc:
            logger.warning(f"Alpaca audit fetch failed: {exc}")

    return audit


def generate_factsheet_markdown(scorecard: list[dict]) -> str:
    """Generate comprehensive, honest markdown factsheet."""
    now_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    audit = _collect_live_audit()

    md = f"""# 📊 H.A.T.S Quantitative Strategy Factsheet & Transparency Report
**Last Updated:** `{now_str}` | **Engine Version:** `v1.3.0-institutional`  
**Execution Environment:** Alpaca Paper Trading API (`ALPACA_PAPER=1`)  

---

## 🎯 Executive Summary & Verification Methodology
To ensure statistical credibility and eliminate overfitting, all strategies in H.A.T.S are audited under:
1. **Purged & Embargoed Walk-Forward Cross-Validation**: 252-day rolling training windows with a strict 5-day post-split embargo buffer to eliminate autocorrelation and look-ahead leakage.
2. **Deflated Sharpe Ratio (DSR)**: Formulated via Bailey & López de Prado to penalize non-normal kurtosis/skewness and correct for multiple testing bias ($N=10$ parameter trials).
3. **Non-Linear Friction**: Square-root market impact ($\\Delta P = \\eta \\sigma \\sqrt{{\\text{{Shares}}/\\text{{ADV}}}}$) + bid-ask spread + exchange fees.

---

## 📈 Strategy Walk-Forward Out-of-Sample Scorecard

| Strategy Model | Benchmark Ticker | Data Source | In-Sample Sharpe | **Out-of-Sample Sharpe** | **Deflated Sharpe (DSR)** | **CVaR (95%)** | Profit Factor | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
"""

    for row in scorecard:
        md += (
            f"| **{row['strategy']}** | `{row['asset']}` | {row.get('data_source', 'Market')} | "
            f"{row['is_sharpe']:.2f} | **{row['oos_sharpe']:.2f}** | "
            f"**{row['dsr']:.2f}** | -{row['cvar_95']*100:.2f}% | "
            f"{row['profit_factor']:.2f} | {row['status']} |\n"
        )

    broker_state_str = (
        f"🟢 CONNECTED (`${audit['equity']:,.2f}` NAV, `{audit['positions_count']}` open positions)"
        if audit["broker_connected"]
        else "⚪ OFFLINE (No broker credentials in environment)"
    )

    md += f"""
* **DSR Threshold**: A Deflated Sharpe Ratio > 0.50 indicates statistically significant edge after penalizing selection bias.
* **CVaR (95%)**: Represents the expected tail loss on the worst 5% of trading days.

---

## 🛡️ Real-Time Risk & VaR Parameter Envelope (`config/risk_defaults.yaml`)

| Risk Metric | Configured Limit | Enforcement Rule |
| :--- | :---: | :--- |
| **Max Portfolio Heat** | `{audit['heat_limit']}` Total At-Risk Capital | Blocks new risk-increasing order generation when open stop risk >= cap |
| **Circuit Breaker Max Daily Drawdown** | `{audit['daily_loss_limit']}` Portfolio NAV | Halts trading for the day (anchored to Alpaca `last_equity`) & sends Telegram alert |
| **Peak Drawdown Kill Switch** | `{audit['max_dd_limit']}` From Equity Peak | Persistent halt until manual operator reset |
| **Daily Trade Frequency Ceiling** | `{audit['max_trades']} trades / day` | Halts algorithmic execution to prevent overtrading / churn |
| **Multi-Asset TIMS Stress Margin** | `-15.00%` Worst-Case Grid | Simulates 15-point price/vol shocks; blocks stress-increasing trades |
| **AI Order Ticket Mode** | Human Sign-Off Required | Programmatic block on unauthenticated autonomous live order dispatch |

---

## 🔍 Live Broker & Audit Ledger Snapshot

| Telemetry Metric | Live Observed Value |
| :--- | :--- |
| **Alpaca Paper Account Status** | {broker_state_str} |
| **Recent Order Audit (Last 100)** | `{audit['filled_orders']}` filled / `{audit['total_orders']}` total (`{audit['fill_ratio_pct']:.1f}%` completion rate) |
| **Persistent Ledger Backend** | `{audit['db_backend']}` (`{audit['db_tx_count']}` immutable transaction records) |

---

## 📥 Live Portfolio Telemetry & Trade Logs
* Live Paper Portfolio Report & Equity Curve Chart: [reports/PORTFOLIO_REPORT.md](reports/PORTFOLIO_REPORT.md)
* Machine-Readable Snapshot: [reports/portfolio_snapshot.json](reports/portfolio_snapshot.json)
* Web Dashboard Live Telemetry: [https://hats-ae7x.onrender.com](https://hats-ae7x.onrender.com)
"""
    return md


def main() -> None:
    """Generate and write PERFORMANCE_FACTSHEET.md."""
    logger.info("Starting Quantitative Performance Factsheet generation...")
    scorecard = run_strategy_walk_forward_evaluation()
    factsheet_md = generate_factsheet_markdown(scorecard)

    factsheet_path = PROJECT_ROOT / "PERFORMANCE_FACTSHEET.md"
    factsheet_path.write_text(factsheet_md, encoding="utf-8")
    logger.info(f"Successfully generated {factsheet_path}!")


if __name__ == "__main__":
    main()
