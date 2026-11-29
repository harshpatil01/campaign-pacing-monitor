"""Smoke tests for the report: files are written and rows are sorted by urgency."""

import pandas as pd
from openpyxl import load_workbook

from pacing.pacing import load_data, pacing_metrics
from pacing.report import sort_by_urgency, write_excel


def sample_report() -> pd.DataFrame:
    # Use real metrics, with statuses filled in by hand so this test
    # does not depend on classify_status.
    campaigns, delivery = load_data()
    report = pacing_metrics(campaigns, delivery)
    report["status"] = ["On track", "Ended", "At risk", "Overpacing"] * 3
    return report


def test_most_urgent_first():
    ordered = sort_by_urgency(sample_report())
    assert ordered["status"].iloc[0] == "At risk"
    assert ordered["status"].iloc[-1] == "Ended"


def test_excel_is_written_with_status_first(tmp_path):
    path = tmp_path / "report.xlsx"
    write_excel(sample_report(), path)
    ws = load_workbook(path)["Pacing"]
    assert ws["A1"].value == "Status"
    assert ws.max_row == 13  # header + 12 campaigns
