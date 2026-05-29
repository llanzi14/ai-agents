"""Tests for the parsing/normalization logic in each source (no network)."""

from __future__ import annotations

import os
from datetime import date

from investment_bot.models import BUY, SELL
from investment_bot.sources.congress import CongressSource
from investment_bot.sources.form4 import parse_form4_xml
from investment_bot.sources.thirteenf import (
    diff_holdings,
    parse_information_table_xml,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


# --- Congress -------------------------------------------------------------
def _congress():
    return CongressSource({}, "test-agent")


def test_congress_parse_basic():
    records = [
        {
            "representative": "Hon. Nancy Pelosi",
            "ticker": "NVDA",
            "asset_description": "NVIDIA Corp",
            "type": "purchase",
            "amount": "$1,000,001 - $5,000,000",
            "transaction_date": "2024-01-02",
            "disclosure_date": "2024-02-01",
        },
        {
            "representative": "Hon. Someone Else",
            "ticker": "AAPL",
            "type": "sale_full",
            "amount": "$1,001 - $15,000",
            "transaction_date": "2024-01-03",
        },
    ]
    # Watchlist filters to just Pelosi.
    txns = _congress().parse(records, "house", ["Pelosi"])
    assert len(txns) == 1
    t = txns[0]
    assert t.investor == "Nancy Pelosi"
    assert t.action == BUY
    assert t.ticker == "NVDA"
    assert t.transaction_date == date(2024, 1, 2)
    assert t.amount_usd_low == 1_000_001
    assert t.amount_usd_high == 5_000_000
    assert t.amount_usd == (1_000_001 + 5_000_000) / 2


def test_congress_empty_watchlist_tracks_all():
    records = [
        {"senator": "A", "ticker": "X", "type": "sale", "amount": "$1 - $2"},
        {"senator": "B", "ticker": "Y", "type": "purchase", "amount": "$1 - $2"},
    ]
    txns = _congress().parse(records, "senate", [])
    assert len(txns) == 2
    assert {t.action for t in txns} == {BUY, SELL}


def test_congress_skips_unknown_action():
    records = [{"representative": "A", "ticker": "X", "type": "exchange", "amount": "$1 - $2"}]
    assert _congress().parse(records, "house", []) == []


# --- Form 4 ---------------------------------------------------------------
def test_form4_parse():
    with open(os.path.join(FIXTURES, "form4_sample.xml"), "rb") as fh:
        txns = parse_form4_xml(fh.read(), source_url="http://example/f4")
    assert len(txns) == 2
    sell, buy = txns[0], txns[1]
    assert sell.action == SELL
    assert sell.ticker == "TSLA"
    assert sell.company == "Tesla, Inc."
    assert sell.investor == "Musk Elon"
    assert sell.shares == 1000
    assert sell.price == 200.50
    assert sell.transaction_date == date(2024, 3, 1)
    assert sell.amount_usd == 1000 * 200.50
    assert buy.action == BUY


# --- 13F ------------------------------------------------------------------
def test_13f_parse_information_table():
    with open(os.path.join(FIXTURES, "form13f_sample.xml"), "rb") as fh:
        holdings = parse_information_table_xml(fh.read())
    assert set(holdings) == {"037833100", "594918104"}
    assert holdings["037833100"]["issuer"] == "APPLE INC"
    assert holdings["037833100"]["shares"] == 5000
    assert holdings["037833100"]["value"] == 1_000_000


def test_13f_diff_detects_buys_and_sells():
    prev = {"037833100": 5000.0, "594918104": 2000.0, "GONE": 100.0}
    current = {
        "037833100": {"issuer": "APPLE INC", "shares": 6000.0, "value": 0},  # increase -> BUY
        "594918104": {"issuer": "MSFT", "shares": 1000.0, "value": 0},       # decrease -> SELL
        "NEW123": {"issuer": "NEW CO", "shares": 10.0, "value": 0},          # new -> BUY
        # GONE removed -> SELL
    }
    changes = {(c, a) for c, a, _ in diff_holdings(prev, current)}
    assert ("037833100", BUY) in changes
    assert ("594918104", SELL) in changes
    assert ("NEW123", BUY) in changes
    assert ("GONE", SELL) in changes


def test_13f_diff_no_change():
    prev = {"X": 100.0}
    current = {"X": {"issuer": "X", "shares": 100.0, "value": 0}}
    assert diff_holdings(prev, current) == []
