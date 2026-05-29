"""SEC Form 13F-HR institutional holdings (fund managers like Buffett, Burry).

13F filings are quarterly *snapshots* of holdings, not transactions. To derive
buy/sell signals we diff the latest snapshot against the previously stored one
(persisted in :class:`~investment_bot.state.State`):

  * position appears / share count rises  -> BUY
  * share count falls / position disappears -> SELL

On the very first observation of a fund we just record the snapshot and emit
nothing, to avoid a flood of "new position" alerts for an entire portfolio.

Holdings are keyed by CUSIP (13F does not include tickers); the issuer name is
carried through for human-readable alerts.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from xml.etree import ElementTree as ET

from .. import http
from ..models import BUY, SELL, Transaction
from ..state import State
from .base import Source

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/index.json"
FILE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


def _pad_cik(cik: str) -> str:
    return str(cik).strip().lstrip("0").zfill(10)


def _local(tag: str) -> str:
    """Strip XML namespace: '{...}infoTable' -> 'infoTable'."""
    return tag.split("}")[-1]


def _find_local(node: ET.Element, name: str) -> Optional[ET.Element]:
    for child in node.iter():
        if _local(child.tag) == name:
            return child
    return None


def parse_information_table_xml(xml_bytes: bytes) -> dict[str, dict]:
    """Parse a 13F information table into {cusip: {issuer, shares, value}}.

    Multiple rows for the same CUSIP (different managers/classes) are summed.
    """
    root = ET.fromstring(xml_bytes)
    holdings: dict[str, dict] = {}
    for el in root.iter():
        if _local(el.tag) != "infoTable":
            continue
        issuer = shares = value = cusip = None
        for child in el:
            tag = _local(child.tag)
            if tag == "nameOfIssuer":
                issuer = (child.text or "").strip()
            elif tag == "cusip":
                cusip = (child.text or "").strip().upper()
            elif tag == "value":
                value = (child.text or "").strip()
            elif tag == "shrsOrPrnAmt":
                amt = _find_local(child, "sshPrnamt")
                if amt is not None:
                    shares = (amt.text or "").strip()
        if not cusip:
            continue
        try:
            shares_f = float(shares) if shares else 0.0
        except ValueError:
            shares_f = 0.0
        try:
            value_f = float(value) if value else 0.0
        except ValueError:
            value_f = 0.0
        if cusip in holdings:
            holdings[cusip]["shares"] += shares_f
            holdings[cusip]["value"] += value_f
        else:
            holdings[cusip] = {"issuer": issuer or cusip, "shares": shares_f, "value": value_f}
    return holdings


def diff_holdings(
    prev: dict[str, float], current: dict[str, dict]
) -> list[tuple[str, str, dict]]:
    """Return [(cusip, action, holding)] for changes vs the previous snapshot."""
    changes: list[tuple[str, str, dict]] = []
    for cusip, holding in current.items():
        prev_shares = prev.get(cusip, 0.0)
        if holding["shares"] > prev_shares:
            changes.append((cusip, BUY, holding))
        elif holding["shares"] < prev_shares:
            changes.append((cusip, SELL, holding))
    for cusip, prev_shares in prev.items():
        if cusip not in current and prev_shares > 0:
            changes.append((cusip, SELL, {"issuer": cusip, "shares": 0.0, "value": 0.0}))
    return changes


class ThirteenFSource(Source):
    name = "13f"

    def _latest_13f(self, cik: str) -> Optional[dict]:
        padded = _pad_cik(cik)
        data = http.get_json(SUBMISSIONS_URL.format(cik=padded), self.user_agent)
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        for i, form in enumerate(forms):
            if form == "13F-HR":
                return {
                    "accession": recent["accessionNumber"][i],
                    "filing_date": recent.get("filingDate", [None] * (i + 1))[i],
                    "report_date": recent.get("reportDate", [None] * (i + 1))[i],
                }
        return None

    def _fetch_information_table(self, cik: str, accession: str) -> dict[str, dict]:
        cik_num = _pad_cik(cik).lstrip("0")
        acc_nodash = accession.replace("-", "")
        index = http.get_json(
            INDEX_URL.format(cik=cik_num, acc_nodash=acc_nodash), self.user_agent
        )
        items = index.get("directory", {}).get("item", [])
        xml_files = [it["name"] for it in items if it.get("name", "").endswith(".xml")]
        # Try each xml file; the information table is the one that parses to rows.
        for name in xml_files:
            try:
                xml = http.get(
                    FILE_URL.format(cik=cik_num, acc_nodash=acc_nodash, doc=name),
                    self.user_agent,
                    accept="application/xml",
                )
                holdings = parse_information_table_xml(xml)
                if holdings:
                    return holdings
            except Exception:  # noqa: BLE001
                continue
        return {}

    def fetch(self, state: State) -> list[Transaction]:
        results: list[Transaction] = []
        for entry in self.config.get("watch", []) or []:
            cik = entry.get("cik")
            label = entry.get("name", cik)
            if not cik:
                continue
            key = f"13f:{_pad_cik(cik)}"
            try:
                latest = self._latest_13f(cik)
                if not latest:
                    continue
                # Skip if we've already processed this exact filing.
                marker = f"{key}:{latest['accession']}"
                if state.is_seen(marker):
                    continue
                current = self._fetch_information_table(cik, latest["accession"])
            except Exception as err:  # noqa: BLE001
                print(f"[13f] {label} failed: {err}")
                continue
            if not current:
                continue

            report_date = None
            if latest.get("report_date"):
                try:
                    report_date = datetime.strptime(
                        latest["report_date"], "%Y-%m-%d"
                    ).date()
                except ValueError:
                    report_date = None
            disclosed = None
            if latest.get("filing_date"):
                try:
                    disclosed = datetime.strptime(
                        latest["filing_date"], "%Y-%m-%d"
                    ).date()
                except ValueError:
                    disclosed = None

            snapshot = {c: h["shares"] for c, h in current.items()}
            first_time = not state.has_holdings(key)
            if not first_time:
                prev = state.get_holdings(key)
                for cusip, action, holding in diff_holdings(prev, current):
                    results.append(
                        Transaction(
                            source=self.name,
                            investor=label,
                            action=action,
                            ticker="",  # 13F has no ticker, only CUSIP
                            company=f"{holding['issuer']} (CUSIP {cusip})",
                            transaction_date=report_date,
                            disclosed_date=disclosed,
                            shares=holding.get("shares"),
                            amount_usd_low=holding.get("value") or None,
                            amount_usd_high=holding.get("value") or None,
                            source_url=FILE_URL.format(
                                cik=_pad_cik(cik).lstrip("0"),
                                acc_nodash=latest["accession"].replace("-", ""),
                                doc="",
                            ),
                            raw={"cusip": cusip},
                        )
                    )
            # Record snapshot + mark filing processed regardless.
            state.set_holdings(key, snapshot)
            state.mark_seen([f"{key}:{latest['accession']}"])
        return results
