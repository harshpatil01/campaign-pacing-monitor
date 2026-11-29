# Campaign Pacing Monitor

A Python tool that checks every morning whether ad campaigns are on track to deliver the impressions that were booked, and flags the ones that need attention.

**[▶ Live dashboard](https://campaign-pacing-monitor.lovable.app)** (no install needed) · [Streamlit version](https://campaign-pacing-monitor.streamlit.app) · [Run it locally](#how-to-run)

**Context:** personal project · fully synthetic data · built with AI assistance (see [Authorship](#authorship)).

![Pacing report preview](docs/report-preview.png)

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

## Example output

```text
Pacing report as of 2026-11-20 — 12 campaigns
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

**[campaign-pacing-monitor.lovable.app](https://campaign-pacing-monitor.lovable.app)**: a web dashboard with summary cards, a status overview, a filterable campaign table with pacing bars and daily sparklines, and a delivery chart for each campaign.

![Pacing dashboard](docs/lovable-dashboard.png)

Pacing logic in Python; dashboard UI built with Lovable. The Python pipeline writes [`web_data/pacing.json`](web_data/pacing.json), and the dashboard reads that file straight from this repository when the page loads. It shows the statuses and figures exactly as Python calculated them and does not recalculate anything, so the two cannot disagree.

### Streamlit version

The same logic is also available as a Streamlit app with the same look as the web dashboard: summary cards, a status strip, a searchable table with pacing bars and daily sparklines, an Excel download and an interactive delivery chart for each campaign. It follows your light or dark theme.

![Streamlit demo](docs/demo-screenshot.png)

Try it at **[campaign-pacing-monitor.streamlit.app](https://campaign-pacing-monitor.streamlit.app)** (hosted free on Streamlit Community Cloud; if it has been idle it may take about 30 seconds to wake up), or run it locally with `streamlit run streamlit_app.py`.

## Tech stack

Python 3.11+, pandas, NumPy, matplotlib, openpyxl, Streamlit, pytest. Web dashboard: built with Lovable (React, TypeScript, Tailwind, Recharts).

## Data

All advertisers, campaigns and numbers are made up by `pacing/generate_data.py`. The generator is seeded, so it produces the same files every time. No real client, campaign or company data is used.

| File | One row per | Columns |
|---|---|---|
| `data/campaigns.csv` | booked campaign | campaign_id, campaign_name, advertiser, format, start_date, end_date, booked_impressions, budget_eur |
| `data/daily_delivery.csv` | campaign per day | date, campaign_id, impressions, clicks, spend_eur |
| `data/answer_key.csv` | campaign | campaign_id, pattern (used only to test the monitor) |

The generator plants realistic delivery patterns: healthy campaigns, a slow start, two stalls, steady under-delivery and over-delivery, plus one finished and one not-yet-started campaign. Daily volume includes weekday/weekend variation and about ±10% random noise. The report date is fixed at 2026-11-20 so results are reproducible.

## How to run

```bash
git clone https://github.com/harshpatil01/campaign-pacing-monitor.git
cd campaign-pacing-monitor
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m pacing.generate_data   # optional: regenerates the CSVs in data/
python -m pacing.report          # writes output/pacing_report_2026-11-20.xlsx and output/charts/
python -m pacing.export          # writes web_data/pacing.json for web dashboards
pytest                           # runs the tests
streamlit run streamlit_app.py   # opens the interactive demo in your browser
```

## Project structure

```text
campaign-pacing-monitor/
├── data/                  synthetic input CSVs + answer key
├── docs/                  images used in this README
├── pacing/
│   ├── config.py          report date and status thresholds
│   ├── generate_data.py   synthetic data generator
│   ├── pacing.py          pacing maths and status rules
│   ├── report.py          Excel report, charts, console summary
│   └── export.py          JSON export for web dashboards
├── web_data/              pacing.json (exported results for web front ends)
├── tests/                 pytest tests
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

On the synthetic dataset, the monitor flags all 6 campaigns with a planted problem and leaves all healthy live campaigns as "On track". This is checked automatically by `tests/test_against_answer_key.py`. The test suite has 23 tests, covering the pacing maths (including not started, ended, zero booked and stalled cases), the status rules and the report output.

This shows the logic is correct on data built to test it. It does not show how well the thresholds would work on real campaign data.

## Limitations

- Assumes even (linear) delivery across the flight. Real campaigns are often planned with front-loading or day-parting.
- The 7-day run rate reacts slowly to very recent changes and ignores known upcoming events, such as holidays.
- Thresholds are fixed values, not tuned on real data.
- Reads CSV files only. There is no connection to an ad server or reporting API.

## Possible improvements

- A separate "Stalled" status when the recent run rate collapses
- Alert messages, such as email or chat text, for flagged campaigns
- A campaign naming-convention checker
- A SQL (DuckDB) version of the pacing calculation
- A scheduled GitHub Action that runs the report daily

## What I learned

- Pacing alone can hide problems. A stalled campaign can look only slightly behind overall, but projecting at the recent run rate shows it will miss its booking badly.
- Testing against data with known, planted problems is a simple way to check that monitoring logic flags the right campaigns.
- Merging stacked pull requests in the wrong order can send changes to the wrong branch, so merge order matters.

## Authorship

I chose and scoped this project. The code was written with an AI coding assistant (Claude), and the commit history shows this through co-author lines. The web dashboard UI was generated with Lovable from prompts I reviewed and refined. The idea is inspired by the kind of daily pacing checks done in ad operations. It is an independent rebuild using synthetic data, not a copy of any employer's tool or process.

## License

MIT
