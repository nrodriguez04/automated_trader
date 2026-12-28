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

Configured defaults: all tickers in the SEC company-ticker mapping, USD $100,000 minimum per reported acquisition line, 30 completed calendar days of filing indexes, Discord delivery, intended 07:00 America/New_York weekdays (06:00 Central). Form 4 only; this is not a complete enumeration of every US equity or an assurance of current broker eligibility.

The scanner uses SEC daily master indexes, rather than querying all companies individually. It rate-limits SEC requests, caches parsed submissions in a local SQLite database, deduplicates accession numbers, and reports failed filing/index requests. The first national 30-day scan may require thousands of filings and take many minutes; subsequent runs use the cache. The date window is based on your local system date and excludes today's incomplete index.

By default, the tracker includes only non-derivative acquisition code P with explicit open-market wording in linked transaction footnotes, excluding identified private transactions. This is a conservative text heuristic, not legal certification; it will miss genuine open-market transactions without that wording. Add `--include-unverified` to include other P acquisitions explicitly labeled "market unverified". Joint filings are not counted as multiple insiders; amendments are labeled and excluded from cluster counts pending reconciliation. Each output line includes a filing link. Three unique qualifying insiders within a rolling 30-day trade-date window are flagged. Reported prices and values may be estimates or weighted averages, not current prices.

### Preview first (Windows PowerShell)

Create an SEC-identifying name and email environment variable locally. Do not put identities, API keys or webhook URLs into this public repository.

```powershell
$env:SEC_IDENTITY = "Your Name you@example.com"
python insider.py --output insider.json
```

This is a preview only; it does not send messages. Override ticker or threshold preferences if needed, e.g. `python insider.py --tickers AAPL MSFT --minimum 100000`.

### Discord setup

In the Discord channel you own/manage, open Settings > Integrations > Webhooks, create a channel webhook and copy its URL. Treat that URL as a secret; anyone possessing it can post to the channel. Rotate it if accidentally shared. Set it in the local terminal only:

```powershell
$env:DISCORD_WEBHOOK_URL = "YOUR_DISCORD_WEBHOOK_URL"
python insider.py --send --output insider.json
```

Only use `--send` once the preview has been reviewed and delivery is authorized. This first send delivers all qualifying unseen rows from the configured lookback, so use a shorter `--days` if desired. Further runs suppress rows acknowledged by Discord using `insider.db`; ambiguous network outcomes can cause a duplicate on retry. Partial SEC scan errors withhold Discord sends. The webhook sends one trade per line, chunks content, disables mentions, and waits for Discord acknowledgement. Cluster labels appear on applicable trade lines.

The intended weekday schedule is 07:00 New York / 06:00 Central. Scheduling is not enabled by this repository change. To set up a persistent schedule after reviewing the preview, use a local scheduled task with secrets provided securely to the running process; do not put secrets in command arguments, task names, GitHub files or logs. A terminal environment variable is not automatically inherited by a separate scheduled task.

House PTR and institutional 13F ingestion are available below; amendment reconciliation, reliable open-market classification and live API/Discord integration testing remain incomplete. House reports are delayed and may only report value ranges; 13F is a quarterly holdings snapshot, not an exact trade list. Disclosure research is never passed to the trading engine.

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

## One-command operational paper launch

The supervisor runs market data polling, the local dashboard, scheduled insider previews, House PTR index retrieval, institutional holdings comparisons, and research reports. It restarts stopped market/dashboard child processes, uses an OS-released worker lock, writes per-job logs and heartbeat status in `data/`, and keeps all trading local and simulated.

Windows PowerShell:

```powershell
git pull
python -m pip install -r requirements-optional.txt
$env:APCA_API_KEY_ID = "YOUR_PAPER_KEY"
$env:APCA_API_SECRET_KEY = "YOUR_PAPER_SECRET"
$env:SEC_IDENTITY = "Your Name you@example.com"
python operations.py check
python operations.py start
```

Open http://127.0.0.1:8765. Leave the process running. Stop with Ctrl+C. It uses `data/market.db` (a fresh $150 simulated balance); the old standalone market.db is not automatically imported. Never run a second standalone worker against this same database. Use `python trader.py --db data/market.db halt` to latch the local risk halt. This is not a real broker-execution kill switch.

To explicitly authorize Discord delivery after reviewing the previous 30-day preview, set the webhook locally and restart with `python operations.py start --send-discord`. Otherwise it never sends messages. Jobs become due after 07:00 New York on weekdays; missed jobs run on the next eligible weekday after that time. Institutional filings are checked monthly for updated quarterly reports. The supervisor uses IANA timezone data (free tzdata package on Windows if needed). It is not automatically installed as a boot service; leave your computer awake and connected, or set up Task Scheduler with secure environment provisioning. No cloud hosting is required.

### Research and disclosure reports

- `python disclosures.py house --output data/house.json`: retrieves the official annual index of recent House PTRs and source PDF links. Add `--extract` to extract conservative electronic stock-purchase candidates with reported value ranges. No exact prices are inferred; manual review remains required, particularly for scans.
- `python disclosures.py 13f --output data/13f.json`: fetches the latest two original quarterly holdings reports for Berkshire, Citadel and Duquesne from SEC EDGAR, aggregates securities by CUSIP/class/option/quantity type and computes changes. Amendments are flagged, not reconciled; corporate actions and other changes can affect reported quantities. This is not trade timing or an exact buy/sell list.
- `python research_runner.py --db data/market.db --output data/research.json`: tests predetermined baseline and experimental strategies on a chronological split with cost stress scenarios. EMA crossover, RSI rebound, and trend pullback are research-only by default. Reports never modify active strategy settings. A rolling sample is not a genuinely independent validation set.
- The dashboard displays feed health, last poll, scheduled job status and summaries of all available reports. API access is loopback only; do not expose this unauthenticated dashboard publicly.

Current market-data loop uses at most the most recent fresh completed timestamp for decisions; missed bars warm indicators only. Pending entries older than ten minutes are removed. Simulated filling at the next observed completed bar is not a guarantee of execution. Market data, SEC and House live endpoints still need testing on your network and account; local testing uses fixtures. No real broker orders or AI API calls are implemented. House PDF extraction is limited to recognizable electronic rows; full amendment reconciliation, production broker paper routing, independently validated strategy promotion and live execution remain incomplete.

## Recommended Windows deployment (setup once)

Use Python 3.11+ and Git on Windows. Clone or pull the repository. Open Windows PowerShell in that directory and run:

```powershell
.\setup-windows.ps1
```

This creates a dedicated virtual environment, installs free optional dependencies, runs tests, prompts securely for **Alpaca paper** key ID/secret, SEC contact name/email, and optional Discord webhook URL, and performs read-only connectivity checks. The paper account endpoint is hardcoded to paper-api.alpaca.markets; the local execution simulator does not send any orders. No credentials are saved in Git; Windows DPAPI encrypts them in the current user's LocalAppData. Only enter keys generated in your Alpaca paper account. The SEC identity is transmitted to SEC as its User-Agent. Discord check reads webhook metadata; it never posts.

If scripts are blocked by local policy, inspect them and follow your organization's policy; for a personal computer, `Set-ExecutionPolicy -Scope Process RemoteSigned` is a session-only adjustment. Do not loosen machine-wide policy.

To preview disclosures, before starting the supervisor:

```powershell
.\preview-insiders.ps1
```

This scans the completed 30-day filing window and saves `data/insider.json`; national initial scan can take substantially longer than subsequent cached scans. No message is sent. Incomplete preview results are labeled, not silently treated as empty.

Start the paper service:

```powershell
.\start-paper.ps1
```

If you approve the preview for delivery, stop the process and use `.\start-paper.ps1 -SendDiscord`. Inspect localhost:8765 and `data/market.log`, `data/operations.json` and the report JSON files. Only corporate Form 4 lines are automatically sent via Discord. House and 13F reports remain dashboard/local research outputs.

Optional launch at Windows logon (run only after successful manual start; first stop that instance):

```powershell
.\stop-paper.ps1
.\install-startup.ps1
Start-ScheduledTask -TaskName "Automated Trader Paper"
```

Pass `-SendDiscord` to the installer only after approving delivery. Task runs under your logged-on Windows user with no stored password or exposed API keys; keep the PC awake, online and logged on. This is not an unattended system service when signed out. Disable automatic startup with `Disable-ScheduledTask -TaskName "Automated Trader Paper"`. Graceful stop uses `.\stop-paper.ps1`. For diagnostics/credential rotation, rerun `.\check-paper.ps1` or `.\setup-windows.ps1` (blank values keep stored credentials). Remove the local credential file to clear saved secrets. The Windows scripts were authored for PowerShell 5.1+ but require testing on your actual Windows machine; the development host is Linux.

The House extractor matches only electronic rows with explicit stock type, ticker, purchase code, two dates and a value range. It filters by lower bound and never invents price. Unrecognized or scanned filings require manual review; machine-extracted candidates are not investment signals. It is tested with synthetic table text, not live PDFs. The local dashboard must remain bound to loopback.
