# Campaign Pacing Monitor

A Python report for the morning delivery check. It compares booked impressions with actual delivery and flags campaigns that may finish above or below target.

**[▶ Live dashboard](https://campaign-pacing-monitor.lovable.app)** (no install needed) · [Streamlit version](https://campaign-pacing-monitor.streamlit.app) · [Run it locally](#how-to-run)

**Context:** personal project · fully synthetic data, simulated live and refreshed daily ([how](#simulated-live-data)) · built with AI assistance (see [Authorship](#authorship)).

## Which campaign needs attention first?

In the [fixed example](#example-output), C005 is pacing at 72.5% but is projected to finish at only 52.5% of its booking. Check the latest daily delivery before deciding how much needs to change. The dashboard uses a rolling sample, so its figures can differ.

[![Dashboard showing a campaign delivery trend and campaigns to review](https://harshpatil01.github.io/harshpatil01/views/pacing.jpg)](https://campaign-pacing-monitor.lovable.app)

[View the Python report preview](docs/report-preview.png) · [Explore the dashboard source](https://github.com/harshpatil01/campaign-pacing-dashboard)

## The problem

In digital advertising operations, each campaign is sold with a fixed number of impressions to be delivered between a start and end date. If delivery falls behind and nobody notices, the campaign under-delivers and the publisher has to give credit or make goods. If it runs too fast, the budget is spent early and the campaign disappears before its end date.

Checking this by hand in spreadsheets is slow, and a campaign that has quietly stalled can look fine in overall totals for days. This project automates the daily check: it works out where each campaign is, where it should be, and where it will end up at its current speed.

## What it does

- Reads booked campaigns and their daily delivery from CSV files
- Calculates pacing, a 7-day run rate and a projected end-of-flight delivery for each campaign
- Gives each campaign a status: **At risk**, **Underpacing**, **Overpacing**, **On track**, **Not started** or **Ended**
- Writes a colour-coded Excel report, sorted with the most urgent campaigns first
- Draws a delivery-vs-target chart for every flagged campaign
- Prints a short summary to the terminal
- Builds an alert email and a Teams/Slack card for flagged campaigns, with an optional AI-written summary ([see below](#pacing-alerts))

## Architecture

```mermaid
flowchart LR
    A["Synthetic data<br/>campaigns.csv<br/>daily_delivery.csv"] --> B["Python pacing engine<br/>pacing.py<br/>pacing %, run rate,<br/>projection, status"]
    B --> C["Excel report + charts<br/>report.py"]
    B --> D["pacing.json<br/>export.py"]
    D --> E["Lovable dashboard<br/>React, reads JSON<br/>from GitHub"]
    B --> F["Streamlit app<br/>streamlit_app.py"]
    B --> G["Alert builder<br/>alerts.py"]
    H["Claude API<br/>(optional)"] -. "draft summary" .-> G
    G --> I{"Guardrail:<br/>only flagged campaigns,<br/>only report numbers"}
    I -- pass --> J["AI summary"]
    I -- fail / no key --> K["Rule-based summary"]
    J --> L["Email (HTML + Excel)<br/>Teams card<br/>Slack message"]
    K --> L
    M["GitHub Actions<br/>on push / on demand<br/>tests → alert → previews"] --> G
    N["Daily refresh 05:00 UTC<br/>simulate.py: new synthetic<br/>data for today"] --> A
```

One calculation feeds everything. The dashboards and the alert show the figures Python calculated, so they can never disagree. The AI only words the summary: it never changes a number or a status, and code checks its answer before it is used.

## Example output

```text
Pacing report as of 2026-11-20 — 12 campaigns   (fixed reference data)
At risk        5
Overpacing     1
On track       4
Not started    1
Ended          1

Needs attention:
  C005  At risk      pacing  72.5%  projected  52.5%  2026Q4_BrightwaterTelecom_CTV
  C012  At risk      pacing  71.6%  projected  58.5%  2026Q4_TidewellWater_Video
  C006  At risk      pacing  67.3%  projected  67.3%  2026Q4_PebblePetFood_Display
  C008  At risk      pacing  69.1%  projected  68.9%  2026Q4_JuniperBank_Native
  C004  At risk      pacing  71.5%  projected  78.3%  2026Q4_MossLaneFurniture_Display
  C007  Overpacing   pacing 137.4%  projected 135.4%  2026Q4_VelaTravel_Video
```

A stalled campaign: delivery was ahead of target, then almost stopped. Overall pacing (72.5%) looks only mildly behind, but the projection at the current run rate shows it will finish at about half of what was booked.

![Stalled campaign chart](docs/chart-stalled-C005.png)

## Interactive dashboard

**[campaign-pacing-monitor.lovable.app](https://campaign-pacing-monitor.lovable.app)**: a web dashboard with summary cards, a status overview, a filterable campaign table with pacing bars and daily sparklines, a delivery chart for each campaign, CSV/PDF/Excel export, and an [Alerts page](https://campaign-pacing-monitor.lovable.app/alerts) that shows the sample alert email and Teams card produced by the Python pipeline.

**Ops Copilot.** An "Ask Copilot" drawer answers questions like "Generate morning action plan" about today's data. It runs on the [Lovable AI Gateway](https://docs.lovable.dev) through one stateless server function, with no database, sign-in or stored questions. Code checks every answer before it is shown: campaigns must exist in the data and every percentage must match a figure Python calculated. If a check fails, or the AI is unavailable, the Copilot shows a rule-based summary built from the data instead. Visitors get 5 questions per browser session.

![Pacing dashboard](docs/lovable-dashboard.png)

Pacing logic in Python; dashboard UI built with Lovable. The Python pipeline writes [`web_data/pacing.json`](web_data/pacing.json), and the dashboard reads that file straight from this repository when the page loads. It shows the statuses and figures exactly as Python calculated them and does not recalculate anything, so the two cannot disagree. The dashboard's source code is in its own repository, [campaign-pacing-dashboard](https://github.com/harshpatil01/campaign-pacing-dashboard), which stays in sync with the Lovable editor.

### Streamlit version

The same logic is also available as a Streamlit app with the same look as the web dashboard: summary cards, a status strip, a searchable table with pacing bars and daily sparklines, an Excel download and an interactive delivery chart for each campaign. It follows your light or dark theme.

![Streamlit demo](docs/demo-screenshot.png)

Try it at **[campaign-pacing-monitor.streamlit.app](https://campaign-pacing-monitor.streamlit.app)** (hosted free on Streamlit Community Cloud; if it has been idle it may take about 30 seconds to wake up), or run it locally with `streamlit run streamlit_app.py`.

## Pacing alerts

An ad ops team doesn't want to open a dashboard to find out something is wrong. `python -m pacing.alerts` turns the report into an alert people can act on:

- **HTML email digest** with a subject line like *"Pacing alert 20 Nov 2026: 5 at risk, 1 overpacing"*, summary cards, a colour-coded table of flagged campaigns, a link to the dashboard and the Excel report attached. It uses only tables and inline styles, so it renders in Outlook and Gmail.
- **Microsoft Teams card** (Adaptive Card for a Teams Workflows webhook) and a **Slack message** (Block Kit) with the same content.
- **"What needs action today" summary.** If an Anthropic API key is set, Claude writes it from the flagged rows. Its answer is used only if code checks pass: every campaign it names must be flagged, and every percentage must appear in the report. Otherwise, or with no key, a rule-based template writes it. The alert never depends on the AI, and the AI never changes a number or status.

![Sample alert email](docs/sample-alert.png)

Latest alert preview, refreshed daily: [email HTML](docs/sample-alert/email.html) · [Teams card JSON](docs/sample-alert/teams_card.json) · [Slack JSON](docs/sample-alert/slack_message.json) · [summary](docs/sample-alert/summary.md). The screenshot above is from the 20 Nov reference data, and the previews use the rule-based summary unless an API key is set.

**Safe by default.** It runs as a dry run and writes these previews to `output/alerts/` without sending anything. With `--send`, it delivers only to channels configured through environment variables (`SMTP_USER`, `SMTP_PASSWORD`, `ALERT_RECIPIENTS`, `TEAMS_WEBHOOK_URL`, `SLACK_WEBHOOK_URL`, `ANTHROPIC_API_KEY`). No secret or address is stored in the repo. Settings that aren't secret (which statuses alert, dashboard link, AI model) are in [`alerts.toml`](alerts.toml).

**Runs in GitHub Actions.** [`.github/workflows/pacing-alert.yml`](.github/workflows/pacing-alert.yml) runs the tests and builds the alert on every push to `main`, or on demand with *Run workflow*. Each run shows the summary on its run page and uploads the previews as a downloadable artifact. Sending happens only when *send* is ticked and the secrets exist. The [daily refresh](#simulated-live-data) also rebuilds the alert previews every morning, still without sending anything.

This is a portfolio demo on synthetic data. It is not deployed at any company.

## How this would run at an agency

*This is a portfolio demo on synthetic data. It is not deployed anywhere. This section describes how the same design would fit a real ad ops team.*

**Who uses it.** Ad operations and trafficking teams at a publisher, sales house or agency. Account managers see the alert too, because they are the ones who call the client about an under-delivering campaign.

**The daily workflow.**

1. **Early morning:** yesterday's delivery lands from the ad server. The pipeline runs on a schedule, recalculates pacing for every live campaign and sends the alert to the team's Teams channel and inbox.
2. **Morning stand-up:** the team works down the alert, most urgent first. *At risk* means act today: raise priority or frequency caps, widen targeting, add inventory, or agree a make-good with sales. *Overpacing* means cap daily delivery before the budget runs out. *Underpacing* means watch it and check again tomorrow.
3. **During the day:** traffickers open the dashboard for the detail on a campaign (delivery curve, projection, days left) before changing its setup in the ad server.
4. **Next morning:** the new run shows whether yesterday's fixes worked.

**What would change with real data.**

| Here (demo) | In production |
|---|---|
| Seeded CSV files | Scheduled ingestion from the ad server's reporting API (for example Google Ad Manager or Xandr) |
| Files in the repo | A data warehouse table (for example BigQuery or Snowflake), with the pacing logic as SQL or a dbt model |
| Fixed report date | Runs daily on a schedule, plus a check that yesterday's data is complete before alerting |
| Even-delivery target | The campaign's own delivery plan (front-loaded, day-parted, or with holidays excluded) |
| Fixed thresholds | Thresholds per format or client, tuned on past campaigns |
| Preview files only | Real recipients and channels, with each team's Teams channel and an owner per campaign |
| Single run | Compare with yesterday, so the alert says what changed and stays quiet when nothing did |

**Why it is worth it.** A stalled campaign can look only slightly behind in total delivery for days. The projection catches it while there is still time to recover delivery, instead of at the end of the flight when the only option is a make-good or a credit.

## Tech stack

Python 3.11+, pandas, NumPy, matplotlib, openpyxl, Streamlit, pytest, GitHub Actions, Anthropic API (optional, for the alert summary). Web dashboard: built with Lovable (React, TypeScript, Tailwind, Recharts; Copilot via Lovable AI Gateway), code in [campaign-pacing-dashboard](https://github.com/harshpatil01/campaign-pacing-dashboard).

## Data

All advertisers, campaigns and numbers are made up by `pacing/generate_data.py`. The generator is seeded, so it produces the same files every time. No real client, campaign or company data is used.

| File | One row per | Columns |
|---|---|---|
| `data/campaigns.csv` | booked campaign | campaign_id, campaign_name, advertiser, format, start_date, end_date, booked_impressions, budget_eur |
| `data/daily_delivery.csv` | campaign per day | date, campaign_id, impressions, clicks, spend_eur |
| `data/answer_key.csv` | campaign | campaign_id, pattern (used only to test the monitor) |

The generator plants realistic delivery patterns: healthy campaigns, a slow start, two stalls, steady under-delivery and over-delivery, plus one finished and one not-yet-started campaign. Daily volume includes weekday/weekend variation and about ±10% random noise. The reference dataset in `data/` uses a fixed report date (2026-11-20) so the tests and the examples in this README are reproducible.

### Simulated live data

The dashboards don't stay frozen on one date. Every morning at 05:00 UTC, a GitHub Action ([`daily-refresh.yml`](.github/workflows/daily-refresh.yml)) runs `python -m pacing.simulate`. It:

1. regenerates the synthetic campaigns for today's date into `live/`, with flights placed relative to today so there are always live campaigns and the same planted problems;
2. rebuilds `web_data/pacing.json` (read by the Lovable dashboard) and the alert previews in `docs/sample-alert/`;
3. commits the result to `main` as one bot commit per day. Streamlit picks it up automatically.

The random seed comes from the date, so any given day is reproducible, while the day-to-day noise changes. The tests always use the fixed reference data, and nothing is emailed or posted. It is still entirely synthetic: "live" here means the dates move, not that the data is real. On some days, normal noise pushes a healthy campaign with a short flight into *Underpacing*, much as real delivery wobbles.

## How to run

```bash
git clone https://github.com/harshpatil01/campaign-pacing-monitor.git
cd campaign-pacing-monitor
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m pacing.generate_data   # optional: regenerates the CSVs in data/
python -m pacing.report          # writes output/pacing_report_<date>.xlsx and output/charts/
python -m pacing.export          # writes web_data/pacing.json for web dashboards
python -m pacing.simulate        # simulated live data for today: live/, pacing.json, alert previews
python -m pacing.alerts          # dry run: writes the alert email and Teams/Slack previews to output/alerts/
pytest                           # runs the tests
streamlit run streamlit_app.py   # opens the interactive demo in your browser
```

## Project structure

```text
campaign-pacing-monitor/
├── data/                  fixed reference CSVs + answer key (used by the tests)
├── live/                  simulated live data for today (refreshed daily by a bot)
├── docs/                  images used in this README
├── pacing/
│   ├── config.py          report date and status thresholds
│   ├── generate_data.py   synthetic data generator
│   ├── pacing.py          pacing maths and status rules
│   ├── report.py          Excel report, charts, console summary
│   ├── export.py          JSON export for web dashboards
│   ├── alerts.py          alert email, Teams/Slack cards, AI summary with checks
│   └── simulate.py        daily simulated live data for today's date
├── web_data/              pacing.json (exported results for web front ends)
├── tests/                 pytest tests
├── .github/workflows/     pacing-alert.yml (alert preview on push / on demand), daily-refresh.yml (05:00 UTC)
├── alerts.toml            alert settings (no secrets)
├── streamlit_app.py       interactive web demo
└── requirements.txt
```

## How it works

| Metric | Formula |
|---|---|
| Expected to date | booked impressions × days elapsed ÷ flight days |
| Pacing % | delivered ÷ expected to date |
| Run rate | average daily impressions over the last 7 days |
| Projected total | delivered + run rate × days remaining |
| Projected % | projected total ÷ booked impressions |

Status rules, checked in this order (thresholds in `pacing/config.py`):

1. No days elapsed → **Not started**
2. No days remaining → **Ended**
3. Pacing above 110% → **Overpacing**
4. Projected below 90% of booked → **At risk**
5. Pacing below 95% → **Underpacing**
6. Otherwise → **On track**

"At risk" is checked before "Underpacing" because a campaign that will miss its booking needs action now, while one that is slightly behind but recovering only needs watching.

## Results

On the synthetic dataset, the monitor flags all 6 campaigns with a planted problem and leaves all healthy live campaigns as "On track". This is checked automatically by `tests/test_against_answer_key.py`. The test suite has 38 tests, covering the pacing maths (including not started, ended, zero booked and stalled cases), the status rules, the report output and the alerts. The alert tests fake the email, webhook and AI calls, including an AI answer with an invented number, which must be rejected.

This shows the logic is correct on data built to test it. It does not show how well the thresholds would work on real campaign data.

## Limitations

- Assumes even (linear) delivery across the flight. Real campaigns are often planned with front-loading or day-parting.
- The 7-day run rate reacts slowly to very recent changes and ignores known upcoming events, such as holidays.
- Thresholds are fixed values, not tuned on real data.
- Reads CSV files only. There is no connection to an ad server or reporting API.

## Possible improvements

- A separate "Stalled" status when the recent run rate collapses
- A campaign naming-convention checker
- A SQL (DuckDB) version of the pacing calculation
- Compare with yesterday's run so alerts only mention what changed

## What I learned

- Pacing alone can hide problems. A stalled campaign can look only slightly behind overall, but projecting at the recent run rate shows it will miss its booking badly.
- Testing against data with known, planted problems is a simple way to check that monitoring logic flags the right campaigns.
- Merging stacked pull requests in the wrong order can send changes to the wrong branch, so merge order matters.

## Authorship

I chose and scoped this project. The code was written with an AI coding assistant (Claude), and the commit history shows this through co-author lines. The web dashboard UI was generated with Lovable from prompts I reviewed and refined. The idea is inspired by the kind of daily pacing checks done in ad operations. It is an independent rebuild using synthetic data, not a copy of any employer's tool or process.

## License

MIT
