"""Configuration loading.

Settings come from a YAML file (see ``config.example.yaml``); secrets come
from environment variables only and are never read from the config file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None  # type: ignore


@dataclass
class Config:
    raw: dict = field(default_factory=dict)

    # --- convenience accessors --------------------------------------------
    @property
    def sources(self) -> dict:
        return self.raw.get("sources", {})

    @property
    def filters(self) -> dict:
        return self.raw.get("filters", {})

    @property
    def notify(self) -> dict:
        return self.raw.get("notify", {})

    @property
    def settings(self) -> dict:
        return self.raw.get("settings", {})

    @property
    def sec_user_agent(self) -> str:
        # Env var wins so the contact email can be set per-deployment.
        return os.environ.get(
            "SEC_USER_AGENT",
            self.settings.get("sec_user_agent", "investment-bot example@example.com"),
        )

    @property
    def state_file(self) -> str:
        return self.settings.get("state_file", ".state/seen.json")

    @property
    def max_alerts_per_run(self) -> int:
        return int(self.settings.get("max_alerts_per_run", 50))

    def source_enabled(self, name: str) -> bool:
        return bool(self.sources.get(name, {}).get("enabled", False))


def load_config(path: str) -> Config:
    if yaml is None:
        raise RuntimeError("PyYAML is required to load config; pip install pyyaml")
    with open(path, "r", encoding="utf-8") as fh:
        data: dict[str, Any] = yaml.safe_load(fh) or {}
    return Config(raw=data)
