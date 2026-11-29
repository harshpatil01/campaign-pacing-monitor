"""End-to-end check: the monitor should flag every campaign that the data
generator planted a problem in, and leave the healthy ones alone."""

import pandas as pd

from pacing import config
from pacing.pacing import compute_pacing, load_data


def test_monitor_matches_planted_patterns():
    campaigns, delivery = load_data()
    report = compute_pacing(campaigns, delivery, config.AS_OF)
    key = pd.read_csv(config.DATA_DIR / "answer_key.csv")
    merged = report.merge(key, on="campaign_id")

    live = merged[~merged["status"].isin(["Not started", "Ended"])]
    healthy = live[live["pattern"] == "normal"]
    problems = live[live["pattern"] != "normal"]

    assert (healthy["status"] == "On track").all(), healthy[["campaign_id", "status"]]
    assert (problems["status"] != "On track").all(), problems[["campaign_id", "status"]]
    assert merged.loc[merged["pattern"] == "over", "status"].eq("Overpacing").all()
