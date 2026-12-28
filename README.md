# Automated Trader

Local quantitative research and autonomous paper-trading MVP. Starting virtual balance: **$150**. Python 3.11+, standard library only, SQLite, browser dashboard. No paid subscription or brokerage deposit needed. No live trading endpoint is implemented.

## Quick start (Windows PowerShell)

```powershell
git clone https://github.com/nrodriguez04/automated_trader.git
cd automated_trader
python -m unittest discover -s tests -v
python trader.py status
python trader.py dashboard
```

Open http://127.0.0.1:8765. From a second terminal, run a deterministic synthetic replay:

```powershell
python demo.py
python trader.py --db demo.db replay demo.csv
python trader.py --db demo.db dashboard
```

Stop the first dashboard before starting the second; both use port 8765. Synthetic data is for functionality checks, not proof of profitability. The normal dashboard may be empty until data arrives.

## Autonomous paper market-data loop

Create a free Alpaca paper account and generate paper API keys (https://alpaca.markets/). In PowerShell, set session environment variables locally; never commit keys or paste them into chat.

```powershell
$env:APCA_API_KEY_ID = "YOUR_PAPER_KEY"
$env:APCA_API_SECRET_KEY = "YOUR_PAPER_SECRET"
python trader.py --db market.db run --once
python trader.py --db market.db run
```

In another terminal:

```powershell
python trader.py --db market.db dashboard
```

The public data API supplies completed 5-minute IEX stock bars. The local engine simulates fills using the **next** observed bar close plus a configurable cost haircut. It does not submit orders to Alpaca. Initial historical bars warm features; stale backlog never generates or fills orders. The engine polls every minute and persists state. A laptop must stay on and connected. The free IEX feed is partial exchange coverage. Verify your account access and market-data behavior; this integration has not been tested end-to-end with credentials.

## Backtests and research

CSV format: header `symbol,ts,close,volume`; ISO 8601 timezone-aware timestamp representing bar close. Use split-adjusted consistent data with point-in-time universe membership. Create a fresh database per experiment:

```powershell
python trader.py --db research.db replay my_bars.csv
python trader.py --db research.db status
```

Three simple baseline strategies run independently: momentum, volume breakout, and mean reversion. Scores are heuristic, not calibrated win probabilities. The implementation is long-only, unleveraged and does not model cash settlement or bid/ask depth, dividends, taxes, partial fills, corporate actions, or overnight gaps beyond observed bars. Stops are evaluated on bar close and may fill substantially worse than intended.

Default guardrails: 20% max initial position allocation, up to three positions, 2% stop / 4% profit exit, 2% UTC-day loss halt, 5% peak-to-trough drawdown halt, modeled 10 bps per side. These are engineering defaults, not recommendations or validated profitable parameters. A halt cancels pending buys and queues exits on the next available fresh bar. It is latched; there is no automatic reset. To halt manually:

```powershell
python trader.py --db market.db halt
```

Do not use real funds until independently validated. The system is not a financial advisor and no profits are promised.

## Insider research (separate, no automated copying)

Set your own EDGAR identity in the session. SEC access is free and rate-limited; the polling client intentionally waits between requests. No credentials or personal information belong in this public repository.

```powershell
$env:SEC_IDENTITY = "Your Name you@example.com"
python insider.py --tickers AAPL MSFT --minimum 10000 --days 30 --output insider.json
```

The command scans recent issuer submissions for Form 4 and 4/A, parses non-derivative acquisitions coded P, filters the minimum notional value, and prints WHO | TICKER | VALUE | PRICE | SEC LINK. Flags three distinct identified insiders within a rolling 30-day trade-date window. Joint ownership is not counted as multiple insiders. Code P covers private purchases too, so it is not sufficient to certify an open-market buy. Amendments may revise earlier reports. Input coverage and network access are not yet integration-tested; partial failures are reported, never silently treated as no filings. No automatic orders use this data.

The EdgarTools library was reviewed as an optional future adapter. This first implementation uses standard-library EDGAR access to keep dependency and setup costs at zero. House PTR and institutional 13F ingestion, amendment reconciliation, filing deduplication across scans, verified open-market footnote classification, daily notifications and scheduling are planned, not implemented. House reports are delayed and may only report value ranges; 13F is a quarterly holdings snapshot, not an exact trade list.

## Cost

- Existing computer, Python, SQLite, local dashboard, GitHub public repository: $0 incremental subscription.
- Alpaca free Basic data: $0 subscription, subject to limits and platform terms.
- EDGAR public data: free subject to fair-access rules.
- Live trading and cloud hosting are not enabled. Internet, electricity, potential execution costs, taxes and optional paid services are not zero.

## Development checkpoints

1. MVP (this commit): local paper engine, replay, three strategies, guardrails, local dashboard, EDGAR prototype, unit tests.
2. Data verification: test live market-data and 30-day Form 4 scan, add raw data snapshots and walk-forward benchmark, handle outages and broker session/settlement.
3. Research: independent holdouts, out-of-sample strategy ranking, realistic fee/slippage stress tests, multiple-testing controls. No automatic promotion.
4. Disclosure research: House PTR + 13F source adapters, deduplication, disclosure-time event study, 07:00 America/New_York weekday digest after approval. Never treat delayed disclosures as contemporaneous trades.
5. Operations: authenticated service, single-worker lock, persistent monitoring, alerts, secret management, independently tested broker paper adapter.
6. Live: separate reviewed implementation, reconciliation, paper validation, broker constraints, explicit owner approval, limited scope, revocable credentials and emergency stop. Not included in this MVP.

Official sources: https://docs.alpaca.markets/us/docs/paper-trading ; https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data ; https://www.sec.gov/files/form4.pdf ; https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f ; https://ethics.house.gov/financial-disclosure/


### Chronological research comparison

```powershell
python research.py my_bars.csv --holdout 0.3
```

Reports each baseline and the combined engine separately on a chronological development and later holdout period, with a simple equal-weight buy-and-hold comparator and base/doubled/quadrupled execution cost assumptions. Holdout evaluation begins with $150 and uses earlier bars only for warm-up; do not repeatedly optimize against the same holdout. This is an initial research report, not a full walk-forward optimizer or a validated performance claim.
