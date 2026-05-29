"""Congressional trades (House + Senate periodic transaction reports).

Uses the well-known public "stock watcher" JSON datasets, whose schema looks
like::

    {
      "transaction_date": "2024-01-02",
      "disclosure_date": "2024-02-01",
      "ticker": "AAPL",
      "asset_description": "Apple Inc",
      "type": "purchase",          # or "sale", "sale_partial", "sale_full"
      "amount": "$1,001 - $15,000",
      "representative": "Hon. Nancy Pelosi",  # or "senator"
    }

Endpoints are configurable so you can point at a mirror or a self-hosted copy.
The parsing logic is fully unit-tested against fixtures.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from .. import http
from ..models import BUY, SELL, Transaction
from ..state import State
from .base import Source


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except (ValueError, AttributeError):
            continue
    return None


def _parse_action(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    v = value.lower()
    if "purchase" in v or v == "buy":
        return BUY
    if "sale" in v or "sold" in v or v == "sell":
        return SELL
    return None


_MONEY = re.compile(r"\$?\s*([\d,]+)")


def _parse_amount_range(value: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    """Parse "$1,001 - $15,000" into (1001.0, 15000.0)."""
    if not value:
        return None, None
    nums = [float(m.replace(",", "")) for m in _MONEY.findall(value)]
    if not nums:
        return None, None
    if len(nums) == 1:
        return nums[0], nums[0]
    return nums[0], nums[1]


def _name_matches(name: str, watch: list[str]) -> bool:
    if not watch:
        return True  # empty watchlist = track everyone
    lname = name.lower()
    return any(w.lower().strip() in lname for w in watch)


class CongressSource(Source):
    name = "congress"

    def parse(self, records: list[dict], chamber: str, watch: list[str]) -> list[Transaction]:
        """Pure parsing step (no network) so it can be unit tested."""
        out: list[Transaction] = []
        for rec in records:
            investor = (
                rec.get("representative")
                or rec.get("senator")
                or rec.get("name")
                or ""
            )
            if not _name_matches(investor, watch):
                continue
            action = _parse_action(rec.get("type"))
            if action is None:
                continue
            low, high = _parse_amount_range(rec.get("amount"))
            out.append(
                Transaction(
                    source=self.name,
                    investor=investor.replace("Hon. ", "").strip(),
                    action=action,
                    ticker=(rec.get("ticker") or "").strip().upper().replace("--", ""),
                    company=(rec.get("asset_description") or "").strip(),
                    transaction_date=_parse_date(rec.get("transaction_date")),
                    disclosed_date=_parse_date(
                        rec.get("disclosure_date") or rec.get("disclosed_date")
                    ),
                    amount_usd_low=low,
                    amount_usd_high=high,
                    source_url=rec.get("ptr_link", "") or "",
                    raw={"chamber": chamber, **rec},
                )
            )
        return out

    def fetch(self, state: State) -> list[Transaction]:
        watch = self.config.get("watch", []) or []
        results: list[Transaction] = []
        feeds = {
            "house": self.config.get("house_url"),
            "senate": self.config.get("senate_url"),
        }
        for chamber, url in feeds.items():
            if not url:
                continue
            try:
                records = http.get_json(url, self.user_agent)
                if isinstance(records, dict):  # some mirrors wrap in {"data": [...]}
                    records = records.get("data", [])
                results.extend(self.parse(records, chamber, watch))
            except Exception as err:  # noqa: BLE001
                print(f"[congress] {chamber} feed failed: {err}")
        return results
