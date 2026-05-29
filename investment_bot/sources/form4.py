"""SEC Form 4 insider transactions (corporate officers, directors, 10% owners).

Flow per tracked reporting owner (identified by CIK):
  1. GET https://data.sec.gov/submissions/CIK##########.json  -> recent filings
  2. Keep filings where form == "4"
  3. Fetch each filing's XML and parse non-derivative transactions
  4. Map acquired/disposed code A/D -> BUY/SELL

The XML parsing is isolated in :meth:`parse_form4_xml` and unit tested with a
fixture, since that is where the real complexity lives.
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
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


def _pad_cik(cik: str) -> str:
    return str(cik).strip().lstrip("0").zfill(10)


def _text(node: Optional[ET.Element], path: str) -> str:
    if node is None:
        return ""
    found = node.find(path)
    if found is None:
        return ""
    # Form 4 wraps many values in a <value> child element.
    val = found.find("value")
    target = val if val is not None else found
    return (target.text or "").strip()


def _to_float(value: str) -> Optional[float]:
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _parse_date(value: str) -> Optional[date]:
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def parse_form4_xml(xml_bytes: bytes, source_url: str = "") -> list[Transaction]:
    """Parse a Form 4 ownership document into normalized transactions."""
    root = ET.fromstring(xml_bytes)

    issuer = root.find("issuer")
    company = _text(issuer, "issuerName")
    ticker = _text(issuer, "issuerTradingSymbol")

    owner = root.find("reportingOwner")
    investor = _text(owner, "reportingOwnerId/rptOwnerName") or _text(
        owner, "rptOwnerName"
    )

    out: list[Transaction] = []
    table = root.find("nonDerivativeTable")
    if table is None:
        return out

    for txn in table.findall("nonDerivativeTransaction"):
        amounts = txn.find("transactionAmounts")
        coding = txn.find("transactionCoding")
        # A = acquired (buy-like), D = disposed (sell-like)
        ad_code = _text(amounts, "transactionAcquiredDisposedCode")
        action = BUY if ad_code == "A" else SELL if ad_code == "D" else None
        if action is None:
            continue
        shares = _to_float(_text(amounts, "transactionShares"))
        price = _to_float(_text(amounts, "transactionPricePerShare"))
        txn_date = _parse_date(_text(txn, "transactionDate"))
        out.append(
            Transaction(
                source="form4",
                investor=investor or "Unknown insider",
                action=action,
                ticker=ticker.upper(),
                company=company,
                transaction_date=txn_date,
                disclosed_date=None,
                shares=shares,
                price=price,
                source_url=source_url,
                raw={"transaction_code": _text(coding, "transactionCode")},
            )
        )
    return out


class Form4Source(Source):
    name = "form4"

    def _recent_form4_filings(self, cik: str) -> list[dict]:
        """Return [{accession, primary_doc, filing_date}] for recent Form 4s."""
        padded = _pad_cik(cik)
        url = SUBMISSIONS_URL.format(cik=padded)
        data = http.get_json(url, self.user_agent)
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accns = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])
        dates = recent.get("filingDate", [])
        out = []
        for i, form in enumerate(forms):
            if form != "4":
                continue
            out.append(
                {
                    "accession": accns[i],
                    "primary_doc": docs[i] if i < len(docs) else "",
                    "filing_date": dates[i] if i < len(dates) else "",
                }
            )
        return out

    def fetch(self, state: State) -> list[Transaction]:
        results: list[Transaction] = []
        for entry in self.config.get("watch", []) or []:
            cik = entry.get("cik")
            label = entry.get("name", cik)
            if not cik:
                continue
            try:
                filings = self._recent_form4_filings(cik)
            except Exception as err:  # noqa: BLE001
                print(f"[form4] submissions for {label} failed: {err}")
                continue
            cik_num = _pad_cik(cik).lstrip("0")
            for filing in filings:
                acc_nodash = filing["accession"].replace("-", "")
                url = ARCHIVES_URL.format(
                    cik=cik_num, acc_nodash=acc_nodash, doc=filing["primary_doc"]
                )
                try:
                    xml = http.get(url, self.user_agent, accept="application/xml")
                    txns = parse_form4_xml(xml, source_url=url)
                except Exception as err:  # noqa: BLE001
                    print(f"[form4] filing {filing['accession']} failed: {err}")
                    continue
                disclosed = _parse_date(filing["filing_date"])
                for t in txns:
                    # Stamp the filing/disclosure date and the configured label.
                    results.append(
                        Transaction(
                            source=t.source,
                            investor=label or t.investor,
                            action=t.action,
                            ticker=t.ticker,
                            company=t.company,
                            transaction_date=t.transaction_date,
                            disclosed_date=disclosed,
                            shares=t.shares,
                            price=t.price,
                            source_url=t.source_url,
                            raw=t.raw,
                        )
                    )
        return results
