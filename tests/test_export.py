"""The JSON export must be valid JSON and agree with the pacing report."""

import json

from pacing.export import build_export
from pacing.pacing import load_data


def test_export_is_valid_json_and_complete():
    campaigns, delivery = load_data()
    data = build_export(campaigns, delivery)
    text = json.dumps(data, allow_nan=False)  # fails if any NaN slipped through
    assert json.loads(text)["summary"]["campaigns"] == 12
    campaign_ids = {row["campaign_id"] for row in data["campaigns"]}
    assert set(data["daily"]) <= campaign_ids


def test_not_started_campaign_has_null_pacing():
    campaigns, delivery = load_data()
    rows = {r["campaign_id"]: r for r in build_export(campaigns, delivery)["campaigns"]}
    assert rows["C010"]["status"] == "Not started"
    assert rows["C010"]["pacing_pct"] is None


def test_summary_counts_match_rows():
    campaigns, delivery = load_data()
    data = build_export(campaigns, delivery)
    flagged = [r for r in data["campaigns"] if r["status"] in ("At risk", "Underpacing", "Overpacing")]
    assert data["summary"]["need_attention"] == len(flagged)
