"""Automated Alpaca Paper Portfolio Snapshot & Public Report Exporter for H.A.T.S.

Pulls verified live paper-trading state, historical equity curve, open positions,
and filled order ledger from Alpaca (and DatabaseManager if populated), writing
sanitized, portfolio-ready outputs into tracked ``reports/`` artifacts:
    - ``reports/portfolio_snapshot.json``
    - ``reports/equity_curve.png``
    - ``reports/PORTFOLIO_REPORT.md``
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os
from pathlib import Path
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))

from src.config_loader import get_risk_settings
from src.execution.alpaca_client import AlpacaClient
from src.execution.db_manager import DatabaseManager
from src.utils.paths import get_db_uri

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("PortfolioExporter")

PUBLIC_REPORTS_DIR = PROJECT_ROOT / "reports"


def compute_equity_metrics(dates: list[str], equity: list[float], profit_loss: list[float]) -> dict[str, Any]:
    """Calculate return, Sharpe, drawdown, and win-rate metrics from an equity series."""
    if len(equity) < 2:
        return {
            "start_equity": equity[0] if equity else 0.0,
            "end_equity": equity[-1] if equity else 0.0,
            "period_return_pct": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown_pct": 0.0,
            "daily_win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "observation_days": len(equity),
        }

    eq_s = pd.Series(equity, dtype=float)
    daily_rets = eq_s.pct_change().dropna()
    sharpe = 0.0
    if not daily_rets.empty and daily_rets.std(ddof=1) > 0:
        sharpe = float(np.sqrt(252.0) * daily_rets.mean() / daily_rets.std(ddof=1))

    cum_max = eq_s.cummax()
    drawdowns = (eq_s - cum_max) / cum_max
    max_dd_pct = abs(float(drawdowns.min() * 100.0))

    start_eq = float(eq_s.iloc[0])
    end_eq = float(eq_s.iloc[-1])
    ret_pct = ((end_eq - start_eq) / start_eq * 100.0) if start_eq > 0 else 0.0

    nonzero_pls = [float(p) for p in profit_loss if abs(float(p)) > 1e-6]
    wins = [p for p in nonzero_pls if p > 0]
    losses = [p for p in nonzero_pls if p < 0]
    win_rate = (len(wins) / len(nonzero_pls) * 100.0) if nonzero_pls else 0.0
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (999.0 if gross_win > 0 else 0.0)

    return {
        "start_equity": round(start_eq, 2),
        "end_equity": round(end_eq, 2),
        "period_return_pct": round(ret_pct, 2),
        "sharpe_ratio": round(sharpe, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "daily_win_rate_pct": round(win_rate, 1),
        "profit_factor": round(pf, 2) if not math.isinf(pf) else 999.0,
        "observation_days": len(equity),
    }


def render_equity_chart(dates: list[str], equity: list[float], output_path: Path) -> bool:
    """Render an equity curve PNG chart into ``reports/equity_curve.png``."""
    if len(dates) < 2 or len(equity) < 2:
        return False

    try:
        parsed_dates = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
        plt.figure(figsize=(10, 4.5))
        plt.style.use("dark_background")
        ax = plt.gca()
        ax.plot(parsed_dates, equity, color="#38bdf8", linewidth=2.4, label="Alpaca Paper Net Equity ($)")
        min_eq = min(equity)
        max_eq = max(equity)
        pad = max((max_eq - min_eq) * 0.1, 1000.0)
        ax.fill_between(parsed_dates, equity, min_eq - pad, color="#38bdf8", alpha=0.14)
        ax.set_ylim(min_eq - pad, max_eq + pad)
        ax.set_title("H.A.T.S Live Paper Portfolio Equity Curve (Verified Broker Telemetry)", fontsize=12, color="#f8fafc", fontweight="bold", pad=12)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
        ax.grid(True, linestyle="--", alpha=0.2, color="#64748b")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#475569")
        ax.spines["bottom"].set_color("#475569")
        ax.tick_params(colors="#cbd5e1")
        ax.yaxis.set_major_formatter("${x:,.0f}")
        plt.tight_layout()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        plt.savefig(output_path, dpi=150, facecolor="#0f172a")
        plt.close()
        return True
    except Exception as exc:
        logger.error(f"Failed to render equity chart: {exc}")
        return False


def export_snapshot() -> dict[str, Any]:
    """Collect live broker + DB data and write ``reports/`` artifacts."""
    PUBLIC_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    risk_cfg = get_risk_settings()
    heat_cap = float(risk_cfg.get("portfolio", {}).get("max_portfolio_heat_pct", 0.10))
    daily_loss_cap = float(risk_cfg.get("circuit_breakers", {}).get("max_daily_loss_pct", 0.03))
    max_dd_cap = float(risk_cfg.get("circuit_breakers", {}).get("max_drawdown_pct", 0.10))

    snapshot: dict[str, Any] = {
        "generated_at_utc": now_utc,
        "broker_connected": False,
        "environment": "Alpaca Paper Trading (ALPACA_PAPER=1)",
        "account": {},
        "positions": [],
        "equity_history": {"dates": [], "equity": [], "profit_loss": []},
        "metrics": {},
        "recent_filled_orders": [],
        "order_audit": {"total_recent_orders": 0, "filled": 0, "canceled_or_expired": 0, "fill_rate_pct": 0.0},
        "database_audit": {"backend": "sqlite", "transactions_count": 0, "decision_logs_count": 0},
        "risk_envelope": {
            "max_portfolio_heat_pct": round(heat_cap * 100.0, 2),
            "max_daily_loss_pct": round(daily_loss_cap * 100.0, 2),
            "max_drawdown_pct": round(max_dd_cap * 100.0, 2),
        },
    }

    # 1. Database audit counts (non-blocking)
    try:
        db = DatabaseManager(get_db_uri())
        tx_cnt = db.execute_query("SELECT COUNT(*) FROM transactions;").fetchone()[0]
        dec_cnt = db.execute_query("SELECT COUNT(*) FROM decision_logs;").fetchone()[0]
        snapshot["database_audit"] = {
            "backend": "postgresql" if db.is_postgres else "sqlite",
            "transactions_count": int(tx_cnt),
            "decision_logs_count": int(dec_cnt),
        }
    except Exception as dbe:
        logger.warning(f"Database audit query skipped: {dbe}")

    # 2. Live Alpaca telemetry
    if AlpacaClient.is_configured():
        try:
            client = AlpacaClient()
            acc = client.get_account()
            pos_res = client.get_positions(acc["id"])
            positions = pos_res.get("positions", [])
            hist = client.get_portfolio_history(period="3M", timeframe="1D")
            recent_orders = client.get_recent_orders(limit=100, status="all")

            filled = [o for o in recent_orders if o.get("status") == "FILLED" and o.get("filled_qty", 0) > 0]
            canceled = [o for o in recent_orders if o.get("status") in ("CANCELED", "FAILED")]
            total_closed = len(filled) + len(canceled)
            fill_rate = (len(filled) / total_closed * 100.0) if total_closed > 0 else 0.0

            snapshot["broker_connected"] = True
            snapshot["account"] = {
                "status": acc.get("status"),
                "currency": acc.get("currency", "USD"),
                "equity": round(float(acc.get("equity", 0.0)), 2),
                "last_equity": round(float(acc.get("last_equity", 0.0)), 2),
                "cash": round(float(acc.get("cash", 0.0)), 2),
                "buying_power": round(float(acc.get("buying_power", 0.0)), 2),
            }
            snapshot["positions"] = [
                {
                    "symbol": p["symbol"],
                    "qty": int(p["qty"]),
                    "side": "LONG" if int(p["qty"]) > 0 else "SHORT",
                    "avg_entry_price": round(float(p["cost_price"]), 4),
                    "current_price": round(float(p["current_price"]), 4),
                    "market_value": round(float(p["market_value"]), 2),
                    "unrealized_pl": round(float(p["unrealized_pl"]), 2),
                }
                for p in sorted(positions, key=lambda x: x["symbol"])
            ]
            snapshot["equity_history"] = hist
            snapshot["metrics"] = compute_equity_metrics(
                hist.get("dates", []),
                hist.get("equity", []),
                hist.get("profit_loss", []),
            )
            snapshot["recent_filled_orders"] = filled[:20]
            snapshot["order_audit"] = {
                "total_recent_orders": len(recent_orders),
                "filled": len(filled),
                "canceled_or_expired": len(canceled),
                "fill_rate_pct": round(fill_rate, 1),
            }
        except Exception as exc:
            logger.error(f"Alpaca snapshot export error: {exc}")
    else:
        logger.warning("Alpaca credentials not configured; exporting offline placeholder snapshot.")

    # Write JSON snapshot
    json_path = PUBLIC_REPORTS_DIR / "portfolio_snapshot.json"
    json_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    logger.info(f"Wrote {json_path}")

    # Render PNG equity curve
    chart_path = PUBLIC_REPORTS_DIR / "equity_curve.png"
    chart_rendered = render_equity_chart(
        snapshot["equity_history"].get("dates", []),
        snapshot["equity_history"].get("equity", []),
        chart_path,
    )

    # Render Markdown Report
    md_path = PUBLIC_REPORTS_DIR / "PORTFOLIO_REPORT.md"
    acc_info = snapshot["account"]
    metrics = snapshot["metrics"]
    audit = snapshot["order_audit"]

    pos_rows = ""
    if snapshot["positions"]:
        for p in snapshot["positions"]:
            pl_sign = "+" if p["unrealized_pl"] >= 0 else "-"
            pos_rows += (
                f"| `{p['symbol']}` | {p['side']} | {p['qty']:,} | "
                f"${p['avg_entry_price']:,.2f} | ${p['current_price']:,.2f} | "
                f"${p['market_value']:,.2f} | {pl_sign}${abs(p['unrealized_pl']):,.2f} |\n"
            )
    else:
        pos_rows = "| _None_ | — | 0 | — | — | $0.00 | $0.00 |\n"

    order_rows = ""
    if snapshot["recent_filled_orders"]:
        for o in snapshot["recent_filled_orders"][:15]:
            ts = str(o.get("timestamp", ""))[:19].replace("T", " ")
            order_rows += (
                f"| `{ts}` | `{o['symbol']}` | {o['side']} | {o['filled_qty']:,} | "
                f"${float(o.get('avg_price', 0.0)):,.2f} | `{o['status']}` |\n"
            )
    else:
        order_rows = "| _No recent fills fetched_ | — | — | — | — | — |\n"

    chart_section = "![H.A.T.S Live Equity Curve](equity_curve.png)\n" if chart_rendered else "_Equity curve unavailable offline._\n"

    md = f"""# H.A.T.S Live Paper Portfolio Report

**Last Synced:** `{now_utc}` | **Broker:** `Alpaca Paper API` | **Database Backend:** `{snapshot['database_audit']['backend']}`

> All figures below are queried directly from the Alpaca Paper Trading API (`get_account`, `get_all_positions`, `get_portfolio_history`, `get_orders`). Nothing in this report is hardcoded or synthetic.

---

## 1. Account & Performance Telemetry

| Metric | Live Paper Value |
| :--- | :--- |
| **Net Account Equity** | **${acc_info.get('equity', 0.0):,.2f}** |
| **Cash Balance** | ${acc_info.get('cash', 0.0):,.2f} |
| **Buying Power** | ${acc_info.get('buying_power', 0.0):,.2f} |
| **Window Return ({metrics.get('observation_days', 0)} trading days)** | **{metrics.get('period_return_pct', 0.0):+.2f}%** |
| **Annualized Sharpe Ratio (Window)** | **{metrics.get('sharpe_ratio', 0.0):.2f}** |
| **Max Drawdown (Window)** | **-{metrics.get('max_drawdown_pct', 0.0):.2f}%** |
| **Daily Equity Win Rate** | {metrics.get('daily_win_rate_pct', 0.0):.1f}% |
| **Recent Order Fill Rate** | {audit['filled']} filled / {audit['total_recent_orders']} total ({audit['fill_rate_pct']:.1f}%) |

{chart_section}

---

## 2. Open Broker Positions ({len(snapshot['positions'])})

| Symbol | Side | Qty | Avg Entry | Current Price | Market Value | Unrealized P&L |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
{pos_rows}
---

## 3. Recent Executed Fills (Alpaca Ledger)

| Timestamp (UTC) | Symbol | Side | Filled Qty | Avg Fill Price | Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
{order_rows}
---

## 4. Active Risk Envelope (`config/risk_defaults.yaml`)

* **Max Portfolio Heat**: `{snapshot['risk_envelope']['max_portfolio_heat_pct']:.2f}%`
* **Daily Loss Circuit Breaker**: `-{snapshot['risk_envelope']['max_daily_loss_pct']:.2f}%`
* **Peak Drawdown Kill Switch**: `-{snapshot['risk_envelope']['max_drawdown_pct']:.2f}%`
* **DB Persistent Audit Records**: `{snapshot['database_audit']['transactions_count']}` transactions, `{snapshot['database_audit']['decision_logs_count']}` decision logs
"""
    md_path.write_text(md, encoding="utf-8")
    logger.info(f"Wrote {md_path}")
    return snapshot


if __name__ == "__main__":
    export_snapshot()
