"""Source interface. A source turns one upstream feed into normalized
:class:`~investment_bot.models.Transaction` objects.

Sources must be defensive: a network hiccup or schema change in one source
should never take down the whole run. ``fetch`` is expected to catch its own
errors and return what it can (the runner also wraps calls in try/except).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Transaction
from ..state import State


class Source(ABC):
    name: str = "base"

    def __init__(self, config: dict, user_agent: str):
        self.config = config
        self.user_agent = user_agent

    @abstractmethod
    def fetch(self, state: State) -> list[Transaction]:
        """Return newly observed transactions (dedup happens in the runner).

        ``state`` is passed because some sources (13F) need prior snapshots to
        compute buy/sell deltas.
        """
        raise NotImplementedError
