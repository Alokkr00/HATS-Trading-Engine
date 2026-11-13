"""Unit tests for CircuitBreaker logic."""

import json
from pathlib import Path
import pytest
from src.risk.circuit_breaker import CircuitBreaker


@pytest.fixture
def temp_cb(tmp_path, monkeypatch):
    """Fixture providing a CircuitBreaker pointing to a temporary state file."""
    state_file = tmp_path / "circuit_breaker_state.json"
    monkeypatch.setattr("src.utils.paths.CIRCUIT_BREAKER_PATH", state_file)
    cb = CircuitBreaker({
        "circuit_breakers": {
            "max_daily_loss_pct": 0.03,
            "max_drawdown_pct": 0.10,
            "max_trades_per_day": 10,
            "cooldown_after_circuit_break_min": 60,
        }
    })
    return cb


def test_circuit_breaker_baseline_equity_anchoring(temp_cb):
    """Verify that baseline_equity correctly anchors daily_start_equity on cold start."""
    # Suppose cold start occurs where state file was empty, current equity is $96,000,
    # but yesterday's closing baseline equity was $100,000.
    # A $96,000 equity against $100,000 baseline is a 4.0% loss (> 3.0% max loss threshold).
    allowed, reason = temp_cb.check(net_liquidity=96000.0, trades_today=0, baseline_equity=100000.0)
    assert not allowed
    assert "Daily loss (4.00%) exceeded limit" in reason
    assert temp_cb.state["daily_start_equity"] == 100000.0


def test_circuit_breaker_normal_trading_allowed(temp_cb):
    """Verify normal trading is allowed within drawdown limits."""
    allowed, reason = temp_cb.check(net_liquidity=99000.0, trades_today=2, baseline_equity=100000.0)
    assert allowed
    assert reason == "Risk checks passed."
