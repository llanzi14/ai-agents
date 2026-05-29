"""Persistent state: which transactions we've already alerted on, plus the
last-seen 13F holdings snapshot per fund (needed to compute buy/sell deltas).

State is a single JSON file. In GitHub Actions it is persisted via the
actions/cache (or committed back) so reruns don't re-notify. Locally it just
lives on disk.
"""

from __future__ import annotations

import json
import os
from typing import Iterable


class State:
    def __init__(self, path: str):
        self.path = path
        self._seen: set[str] = set()
        # source-key -> {cusip/ticker: shares} snapshot from the last 13F filing
        self._holdings: dict[str, dict[str, float]] = {}
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._seen = set(data.get("seen", []))
            self._holdings = data.get("holdings", {})
        except (json.JSONDecodeError, OSError):
            # Corrupt/unreadable state should never crash a run; start fresh.
            self._seen = set()
            self._holdings = {}

    def save(self) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(
                {"seen": sorted(self._seen), "holdings": self._holdings},
                fh,
                indent=2,
            )
        os.replace(tmp, self.path)  # atomic write

    # --- seen-transaction dedup -------------------------------------------
    def is_seen(self, uid: str) -> bool:
        return uid in self._seen

    def mark_seen(self, uids: Iterable[str]) -> None:
        self._seen.update(uids)

    # --- 13F holdings snapshots -------------------------------------------
    def get_holdings(self, key: str) -> dict[str, float]:
        return dict(self._holdings.get(key, {}))

    def set_holdings(self, key: str, holdings: dict[str, float]) -> None:
        self._holdings[key] = holdings

    def has_holdings(self, key: str) -> bool:
        return key in self._holdings
