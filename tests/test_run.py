"""End-to-end run() test: collect -> filter -> dedup -> notify -> persist.

Sources and the Slack notifier are stubbed so no network is touched. The key
guarantee under test: a transaction is alerted exactly once across runs.
"""

from __future__ import annotations

from datetime import date

import investment_bot.run as run_mod
from investment_bot.models import BUY, Transaction


class FakeSource:
    """Stands in for a real source; returns a fixed transaction list."""

    def __init__(self, txns):
        self._txns = txns

    def __call__(self, config, user_agent):  # mimic class constructor
        return self

    def fetch(self, state):
        return self._txns


def _txn(ticker="NVDA"):
    return Transaction(
        source="congress",
        investor="Nancy Pelosi",
        action=BUY,
        ticker=ticker,
        company="NVIDIA Corp",
        transaction_date=date.today(),
        disclosed_date=date.today(),
    )


def _write_config(tmp_path):
    cfg = tmp_path / "config.yaml"
    state = tmp_path / "state.json"
    cfg.write_text(
        "sources:\n"
        "  congress: {enabled: true}\n"
        "  form4: {enabled: false}\n"
        "  thirteenf: {enabled: false}\n"
        "filters: {actions: [BUY, SELL]}\n"
        "notify: {slack: {enabled: true}}\n"
        f"settings: {{state_file: '{state}'}}\n"
    )
    return str(cfg)


def test_run_notifies_once_then_dedups(tmp_path, monkeypatch):
    sent_batches = []

    class FakeNotifier:
        def __init__(self, cfg):
            pass

        def send(self, txns):
            sent_batches.append(list(txns))

    txn = _txn()
    monkeypatch.setitem(run_mod.SOURCE_CLASSES, "congress", FakeSource([txn]))
    monkeypatch.setattr(run_mod, "SlackNotifier", FakeNotifier)

    cfg_path = _write_config(tmp_path)

    # First run: should send the transaction.
    assert run_mod.run(cfg_path) == 0
    assert len(sent_batches) == 1
    assert len(sent_batches[0]) == 1

    # Second run, same transaction: dedup -> nothing sent.
    assert run_mod.run(cfg_path) == 0
    assert len(sent_batches) == 2
    assert sent_batches[1] == []


def test_run_source_failure_is_isolated(tmp_path, monkeypatch):
    class BoomSource:
        def __init__(self, *a):
            pass

        def fetch(self, state):
            raise RuntimeError("feed down")

    monkeypatch.setitem(run_mod.SOURCE_CLASSES, "congress", BoomSource)
    cfg_path = _write_config(tmp_path)
    # A failing source must not crash the run.
    assert run_mod.run(cfg_path, dry_run=True) == 0
