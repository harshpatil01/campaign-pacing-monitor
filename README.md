# Campaign Pacing Monitor

A Python tool that checks whether ad campaigns are on track to deliver their booked impressions, and flags the ones that are not.

> Work in progress. Personal project, built on fully synthetic data.

## Status

- [x] Milestone 1: synthetic campaign data generator
- [x] Milestone 2: pacing logic and tests
- [x] Milestone 3: daily pacing report (Excel + charts)
- [ ] Milestone 4: full README and screenshots

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pacing.generate_data   # writes data/campaigns.csv and data/daily_delivery.csv
pytest                           # runs the tests
python -m pacing.report          # writes output/pacing_report_<date>.xlsx and charts
```

## How pacing is calculated

| Metric | Formula |
|---|---|
| Expected to date | booked impressions × days elapsed ÷ flight days |
| Pacing % | delivered ÷ expected to date |
| Run rate | average daily impressions over the last 7 days |
| Projected total | delivered + run rate × days remaining |
| Projected % | projected total ÷ booked impressions |

Status rules, checked in order (thresholds in `pacing/config.py`): Not started, Ended, Overpacing (pacing above 110%), At risk (projected below 90%), Underpacing (pacing below 95%), otherwise On track.

## Data

All advertisers, campaigns and numbers are made up by `pacing/generate_data.py` (seeded, so it is reproducible). No real client or company data is used.

| File | One row per | Columns |
|---|---|---|
| `data/campaigns.csv` | booked campaign | campaign_id, campaign_name, advertiser, format, start_date, end_date, booked_impressions, budget_eur |
| `data/daily_delivery.csv` | campaign per day | date, campaign_id, impressions, clicks, spend_eur |
| `data/answer_key.csv` | campaign | campaign_id, pattern (the delivery problem planted in the data, used only to validate the monitor) |

The report date is fixed at 2026-11-20, so delivery data runs up to 2026-11-19. Planted patterns: normal, slow start, stalled, under-delivering and over-delivering campaigns, plus one finished and one not-yet-started campaign.

## License

MIT
