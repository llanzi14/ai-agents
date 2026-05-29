# Investment Bot 📈

An [Autopilot](https://www.joinautopilot.com/)-style notification bot. It
watches the public trading disclosures of investors you care about and posts a
**buy/sell alert to Slack** whenever one of them makes a move.

> **Notify-only.** This bot never touches a brokerage or places a trade. It
> only surfaces *publicly disclosed* activity. Nothing here is investment
> advice, and disclosures are legally delayed (Congress up to 45 days, 13F
> quarterly).

## What it tracks

| Source | What it captures | Latency | Examples |
|---|---|---|---|
| **Congress** | House & Senate stock trades (periodic transaction reports) | days–weeks | Pelosi, Crenshaw |
| **SEC Form 4** | Corporate insider buys/sells (officers, directors, 10% owners) | ~1–2 days | Elon Musk |
| **SEC 13F** | Institutional fund holdings, diffed quarter-over-quarter | quarterly | Buffett (Berkshire), Burry (Scion) |

All three are **pluggable** and individually toggleable in `config.yaml`.

## How it works

```
sources/ ──► normalize ──► filter ──► dedup (state) ──► Slack
(Congress, Form4, 13F)   (Transaction)  (size/ticker/   (only new
                                         action/age)     trades)
```

- **Normalization** — every source emits the same `Transaction` shape
  (`investment_bot/models.py`), so filters and notifications are
  source-agnostic.
- **Dedup** — a stable per-transaction id is stored in `.state/seen.json`, so
  you're alerted on each trade exactly once, even across runs.
- **13F deltas** — 13F filings are quarterly *snapshots*, so the bot stores the
  last snapshot per fund and reports the *difference* (new/grown positions =
  BUY, shrunk/exited = SELL). The first time it sees a fund it just records the
  baseline (no alert flood).
- **Resilient** — a single broken feed logs an error and the run continues;
  the job stays green.

## Setup

### 1. Configure who to track

Edit `config.yaml` (committed; contains no secrets). See `config.example.yaml`
for the fully-annotated template. Find SEC CIKs via
[EDGAR company search](https://www.sec.gov/cgi-bin/browse-edgar).

```yaml
sources:
  congress:
    enabled: true
    watch: ["Pelosi", "Crenshaw"]   # substring match; empty = everyone
  form4:
    enabled: true
    watch:
      - { name: "Elon Musk", cik: "0001494730" }
  thirteenf:
    enabled: true
    watch:
      - { name: "Berkshire Hathaway (Warren Buffett)", cik: "0001067983" }
```

### 2. Set up Slack (pick one)

- **Incoming webhook** (simplest): create one at
  <https://api.slack.com/messaging/webhooks> and set `SLACK_WEBHOOK_URL`.
- **Bot token** (richer formatting + chooses channel): create a Slack app with
  `chat:write`, install it, set `SLACK_BOT_TOKEN`, and set `notify.slack.channel`
  in config.

Also set `SEC_USER_AGENT` to something like `"investment-bot you@example.com"`
— the SEC **requires** a contact in the User-Agent or it returns 403.

### 3a. Run on a schedule (GitHub Actions) — recommended

The workflow in `.github/workflows/investment-bot.yml` runs every weekday and
persists dedup state via the Actions cache. Add your secrets under
**Settings → Secrets and variables → Actions**:

- `SLACK_WEBHOOK_URL` *or* `SLACK_BOT_TOKEN`
- `SEC_USER_AGENT`

Trigger a manual test run from the **Actions** tab (use the *dry run* input to
print alerts without sending).

### 3b. Run locally

```bash
pip install -r requirements.txt
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
export SEC_USER_AGENT="investment-bot you@example.com"

# Preview without sending or persisting state:
python -m investment_bot.run --config config.yaml --dry-run

# Real run:
python -m investment_bot.run --config config.yaml
```

## Filters

Tune signal-to-noise in `config.yaml`:

```yaml
filters:
  min_amount_usd: 50000      # drop trades known to be smaller (0 = off)
  actions: ["BUY", "SELL"]   # or just ["BUY"]
  tickers: ["NVDA", "AAPL"]  # only these symbols (empty = all)
  lookback_days: 30          # ignore stale disclosures
```

## Tests

```bash
python -m pytest -q
```

The suite (19 tests) covers parsing for each source against fixtures, the
filter/dedup/state pipeline, Slack formatting, and an end-to-end run proving a
trade is alerted exactly once. **No network access is needed** — all sources
are stubbed or fed fixtures.

## Project layout

```
investment_bot/
  models.py          normalized Transaction + stable dedup id
  config.py          YAML config loader (secrets stay in env)
  state.py           seen-transaction + 13F snapshot persistence
  http.py            HTTP helper (User-Agent, retries; requests/urllib)
  filters.py         size / ticker / action / recency filters
  run.py             entrypoint: collect → filter → dedup → notify → persist
  sources/
    congress.py      House/Senate stock-watcher datasets
    form4.py         SEC EDGAR Form 4 XML
    thirteenf.py     SEC EDGAR 13F-HR + snapshot diffing
  notify/
    base.py          Notifier interface + message formatting
    slack.py         Block Kit via bot token or incoming webhook
tests/               unit + integration tests with fixtures
.github/workflows/   scheduled run
```

## Possible next steps

- **CUSIP → ticker** mapping so 13F alerts show symbols, not CUSIPs.
- **Price/portfolio enrichment** (current price, % of portfolio).
- **More channels** (email digest, Discord, Telegram, push).
- **Daily digest mode** to batch alerts instead of per-trade pings.
- **Manual-approve trading** layer (e.g. Alpaca) behind an explicit opt-in.
