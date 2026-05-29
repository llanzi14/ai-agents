"""Slack delivery.

Two transport options, chosen automatically from the environment:

  * ``SLACK_BOT_TOKEN`` (+ a ``channel`` in config) -> chat.postMessage with
    rich Block Kit formatting (preferred).
  * ``SLACK_WEBHOOK_URL`` -> incoming-webhook post (simplest to set up).

Secrets come from env vars only; the config file just holds the channel name.
"""

from __future__ import annotations

import json
import os
import urllib.request

from ..models import Transaction
from .base import Notifier, format_line

SLACK_POST_URL = "https://slack.com/api/chat.postMessage"


def build_blocks(transactions: list[Transaction]) -> list[dict]:
    """Block Kit payload: a header plus one section per transaction."""
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"📈 {len(transactions)} new investor trade(s)",
            },
        }
    ]
    for t in transactions:
        section: dict = {
            "type": "section",
            "text": {"type": "mrkdwn", "text": format_line(t)},
        }
        if t.source_url:
            section["accessory"] = {
                "type": "button",
                "text": {"type": "plain_text", "text": "Source"},
                "url": t.source_url,
            }
        blocks.append(section)
    return blocks


class SlackNotifier(Notifier):
    def __init__(self, config: dict):
        self.channel = config.get("channel")
        self.bot_token = os.environ.get("SLACK_BOT_TOKEN")
        self.webhook_url = os.environ.get("SLACK_WEBHOOK_URL")

    @property
    def configured(self) -> bool:
        return bool(self.bot_token or self.webhook_url)

    def _post(self, url: str, payload: dict, headers: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            # chat.postMessage returns 200 with {"ok": false} on logical errors.
            if url == SLACK_POST_URL:
                parsed = json.loads(body)
                if not parsed.get("ok"):
                    raise RuntimeError(f"Slack API error: {parsed.get('error')}")

    def send(self, transactions: list[Transaction]) -> None:
        if not transactions:
            return
        if not self.configured:
            print("[slack] no SLACK_BOT_TOKEN or SLACK_WEBHOOK_URL set; skipping")
            return

        blocks = build_blocks(transactions)
        fallback = "\n".join(format_line(t) for t in transactions)

        if self.bot_token:
            self._post(
                SLACK_POST_URL,
                {"channel": self.channel, "text": fallback, "blocks": blocks},
                {
                    "Authorization": f"Bearer {self.bot_token}",
                    "Content-Type": "application/json; charset=utf-8",
                },
            )
        else:
            self._post(
                self.webhook_url,
                {"text": fallback, "blocks": blocks},
                {"Content-Type": "application/json"},
            )
