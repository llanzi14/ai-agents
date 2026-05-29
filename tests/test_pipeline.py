"""Tests for filters, dedup/state, models, and Slack formatting (no network)."""

from __future__ import annotations

from datetime import date

from investment_bot.filters import apply_filters
from investment_bot.models import BUY, SELL, Transaction
from investment_bot.notify.base import format_line
from investment_bot.notify.slack import build_blocks
from investment_bot.state import State


def _txn(**kw):
    base = dict(
        source="congress",
        investor="Nancy Pelosi",
        action=BUY,
        ticker="NVDA",
        company="NVIDIA Corp",
        transaction_date=date(2024, 6, 1),
        disclosed_date=date(2024, 6, 10),
    )
    base.update(kw)
    return Transaction(**base)


# --- models ---------------------------------------------------------------
def test_uid_stable_and_unique():
    a = _txn()
    b = _txn()
    assert a.uid() == b.uid()  # same content -> same id
    c = _txn(action=SELL)
    assert a.uid() != c.uid()  # different action -> different id


def test_amount_usd_from_shares_price():
    t = _txn(amount_usd_low=None, amount_usd_high=None, shares=100, price=2.5)
    assert t.amount_usd == 250.0


# --- filters --------------------------------------------------------------
def test_filter_by_action():
    txns = [_txn(action=BUY), _txn(action=SELL, ticker="AAPL")]
    out = apply_filters(txns, {"actions": ["BUY"]}, today=date(2024, 6, 15))
    assert len(out) == 1 and out[0].action == BUY


def test_filter_by_ticker():
    txns = [_txn(ticker="NVDA"), _txn(ticker="AAPL")]
    out = apply_filters(txns, {"tickers": ["AAPL"]}, today=date(2024, 6, 15))
    assert [t.ticker for t in out] == ["AAPL"]


def test_filter_min_amount_keeps_unknown():
    known_small = _txn(amount_usd_low=100, amount_usd_high=100)
    known_big = _txn(amount_usd_low=10_000, amount_usd_high=10_000, ticker="BIG")
    unknown = _txn(amount_usd_low=None, amount_usd_high=None, ticker="UNK")
    out = apply_filters(
        [known_small, known_big, unknown],
        {"min_amount_usd": 1000},
        today=date(2024, 6, 15),
    )
    tickers = {t.ticker for t in out}
    assert "BIG" in tickers
    assert "UNK" in tickers  # unknown amounts are kept (don't silently drop)
    assert "NVDA" not in tickers  # the small known one dropped


def test_filter_lookback():
    old = _txn(transaction_date=date(2024, 1, 1))
    new = _txn(transaction_date=date(2024, 6, 14), ticker="NEW")
    out = apply_filters(
        [old, new], {"lookback_days": 30}, today=date(2024, 6, 15)
    )
    assert [t.ticker for t in out] == ["NEW"]


# --- state / dedup --------------------------------------------------------
def test_state_roundtrip(tmp_path):
    path = str(tmp_path / "state.json")
    s = State(path)
    t = _txn()
    assert not s.is_seen(t.uid())
    s.mark_seen([t.uid()])
    s.set_holdings("13f:X", {"CUSIP1": 100.0})
    s.save()

    reloaded = State(path)
    assert reloaded.is_seen(t.uid())
    assert reloaded.get_holdings("13f:X") == {"CUSIP1": 100.0}
    assert reloaded.has_holdings("13f:X")


def test_state_corrupt_file_recovers(tmp_path):
    path = str(tmp_path / "state.json")
    with open(path, "w") as fh:
        fh.write("{not valid json")
    s = State(path)  # should not raise
    assert not s.is_seen("anything")


# --- formatting -----------------------------------------------------------
def test_format_line_contains_key_fields():
    line = format_line(_txn())
    assert "BUY" in line
    assert "NVDA" in line
    assert "Nancy Pelosi" in line


def test_build_blocks_structure():
    blocks = build_blocks([_txn(source_url="http://x"), _txn(ticker="AAPL")])
    assert blocks[0]["type"] == "header"
    # header + 2 sections
    assert len(blocks) == 3
    assert blocks[1]["accessory"]["url"] == "http://x"  # source button
