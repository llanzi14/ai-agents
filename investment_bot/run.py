"""Entry point: fetch from enabled sources, filter, dedup, notify, persist.

Run with::

    python -m investment_bot.run --config config.yaml

Designed to be invoked on a schedule (GitHub Actions cron). Exit code is 0 on
a clean run even if individual sources fail, so a single flaky feed doesn't
turn the whole job red.
"""

from __future__ import annotations

import argparse
import sys

from .config import load_config
from .filters import apply_filters
from .models import Transaction
from .notify.base import format_line
from .notify.slack import SlackNotifier
from .sources.congress import CongressSource
from .sources.form4 import Form4Source
from .sources.thirteenf import ThirteenFSource
from .state import State

SOURCE_CLASSES = {
    "congress": CongressSource,
    "form4": Form4Source,
    "thirteenf": ThirteenFSource,
}


def collect(config, state: State) -> list[Transaction]:
    found: list[Transaction] = []
    for key, cls in SOURCE_CLASSES.items():
        if not config.source_enabled(key):
            continue
        source = cls(config.sources.get(key, {}), config.sec_user_agent)
        try:
            txns = source.fetch(state)
            print(f"[{key}] fetched {len(txns)} transaction(s)")
            found.extend(txns)
        except Exception as err:  # noqa: BLE001
            print(f"[{key}] source failed: {err}")
    return found


def run(config_path: str, dry_run: bool = False) -> int:
    config = load_config(config_path)
    state = State(config.state_file)

    transactions = collect(config, state)
    transactions = apply_filters(transactions, config.filters)

    # Dedup against prior runs.
    fresh = [t for t in transactions if not state.is_seen(t.uid())]
    # Newest first, capped to avoid a giant burst on first run.
    fresh.sort(
        key=lambda t: (t.transaction_date or t.disclosed_date or t.transaction_date),
        reverse=True,
    )
    capped = fresh[: config.max_alerts_per_run]

    print(f"{len(fresh)} new transaction(s) after dedup (sending {len(capped)})")

    if dry_run:
        for t in capped:
            print("  " + format_line(t))
        return 0

    notifier = SlackNotifier(config.notify.get("slack", {}))
    if config.notify.get("slack", {}).get("enabled", True):
        notifier.send(capped)

    # Mark everything fetched-and-passed as seen, then persist state.
    state.mark_seen(t.uid() for t in fresh)
    state.save()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Investor buy/sell notification bot")
    parser.add_argument("--config", default="config.yaml", help="path to config YAML")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print alerts to stdout instead of sending to Slack; don't persist state",
    )
    args = parser.parse_args(argv)
    return run(args.config, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
