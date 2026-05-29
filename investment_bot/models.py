"""Normalized data model shared across all trade sources.

Every source (Congress, SEC Form 4, SEC 13F) parses its own raw format and
emits a list of :class:`Transaction` objects. Downstream code (filters,
dedup, notifications) only ever deals with this normalized shape, which keeps
the rest of the system source-agnostic.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from typing import Optional


# Canonical action strings used everywhere downstream.
BUY = "BUY"
SELL = "SELL"


@dataclass(frozen=True)
class Transaction:
    """A single normalized buy/sell event disclosed by a tracked investor."""

    source: str            # "congress" | "form4" | "13f"
    investor: str          # human-readable name, e.g. "Nancy Pelosi"
    action: str            # BUY or SELL
    ticker: str            # best-effort ticker symbol (may be "" if unknown)
    company: str           # issuer / company name
    transaction_date: Optional[date]  # when the trade happened
    disclosed_date: Optional[date]    # when it became public (filing date)
    source_url: str = ""   # link to the underlying filing/disclosure

    # Best-effort economics. Congress reports give ranges; Form 4 gives exact
    # share/price; 13F gives position value. We keep whatever we can.
    amount_usd_low: Optional[float] = None
    amount_usd_high: Optional[float] = None
    shares: Optional[float] = None
    price: Optional[float] = None

    raw: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def amount_usd(self) -> Optional[float]:
        """Single best-estimate notional value, for filtering/sorting.

        Prefers an explicit range midpoint, then shares*price.
        """
        if self.amount_usd_low is not None and self.amount_usd_high is not None:
            return (self.amount_usd_low + self.amount_usd_high) / 2
        if self.amount_usd_low is not None:
            return self.amount_usd_low
        if self.shares is not None and self.price is not None:
            return self.shares * self.price
        return None

    def uid(self) -> str:
        """Stable unique id used to deduplicate across runs.

        Built from the immutable identity of a transaction so the same trade
        is never alerted twice, even if the source re-lists it.
        """
        parts = [
            self.source,
            self.investor.lower().strip(),
            self.action,
            self.ticker.upper().strip(),
            self.company.lower().strip(),
            str(self.transaction_date or ""),
            # shares/price disambiguate multiple same-day trades in one filing
            f"{self.shares or ''}",
            f"{self.price or ''}",
            f"{self.amount_usd_low or ''}",
        ]
        digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
        return digest[:16]
