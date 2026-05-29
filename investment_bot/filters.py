"""Noise-reduction filters applied to normalized transactions."""

from __future__ import annotations

from datetime import date, timedelta

from .models import Transaction


def apply_filters(txns: list[Transaction], cfg: dict, today: date | None = None) -> list[Transaction]:
    today = today or date.today()
    min_amount = float(cfg.get("min_amount_usd", 0) or 0)
    actions = {a.upper() for a in (cfg.get("actions") or [])}
    tickers = {t.upper() for t in (cfg.get("tickers") or [])}
    lookback_days = cfg.get("lookback_days")

    out: list[Transaction] = []
    for t in txns:
        if actions and t.action not in actions:
            continue
        if tickers and t.ticker.upper() not in tickers:
            continue
        if min_amount > 0:
            amt = t.amount_usd
            # Keep trades whose amount is unknown (better to over-alert than miss);
            # only drop those we *know* are below the threshold.
            if amt is not None and amt < min_amount:
                continue
        if lookback_days is not None:
            ref = t.transaction_date or t.disclosed_date
            if ref is not None and ref < today - timedelta(days=int(lookback_days)):
                continue
        out.append(t)
    return out
