"""Notifier interface + shared message formatting."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import BUY, Transaction

_EMOJI = {"BUY": "🟢", "SELL": "🔴"}
_SOURCE_LABEL = {
    "congress": "Congress",
    "form4": "Insider (Form 4)",
    "13f": "Fund (13F)",
}


def _fmt_amount(t: Transaction) -> str:
    if t.amount_usd_low is not None and t.amount_usd_high is not None:
        if t.amount_usd_low == t.amount_usd_high:
            return f"${t.amount_usd_low:,.0f}"
        return f"${t.amount_usd_low:,.0f}–${t.amount_usd_high:,.0f}"
    if t.shares is not None and t.price is not None:
        return f"{t.shares:,.0f} sh @ ${t.price:,.2f} (≈${t.shares * t.price:,.0f})"
    if t.shares is not None:
        return f"{t.shares:,.0f} sh"
    return "amount n/a"


def format_line(t: Transaction) -> str:
    """One-line plain-text summary of a transaction."""
    emoji = _EMOJI.get(t.action, "")
    src = _SOURCE_LABEL.get(t.source, t.source)
    ticker = f"${t.ticker} " if t.ticker else ""
    company = t.company or ""
    when = t.transaction_date or t.disclosed_date or ""
    return (
        f"{emoji} *{t.action}* {ticker}{('— ' + company) if company else ''} | "
        f"{t.investor} | {_fmt_amount(t)} | {when} | _{src}_"
    )


class Notifier(ABC):
    @abstractmethod
    def send(self, transactions: list[Transaction]) -> None:
        raise NotImplementedError
