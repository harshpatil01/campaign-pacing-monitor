"""Build the daily pacing report: Excel file, charts and a console summary.

Run from the repo root:
    python -m pacing.report

Writes to output/ (not committed to git):
    output/pacing_report_<date>.xlsx   one row per campaign, colour-coded by status
    output/charts/<campaign_id>.png    delivery vs target for each flagged campaign
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw charts to files without needing a screen
import matplotlib.pyplot as plt
import matplotlib.ticker
import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from pacing import config
from pacing.pacing import compute_pacing, load_data

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"

# Statuses that need someone to look at the campaign today.
FLAGGED = ["At risk", "Underpacing", "Overpacing"]

# Fill colours for the status column in Excel (soft, print-friendly).
STATUS_COLOURS = {
    "At risk": "F4C7C3",  # red
    "Underpacing": "FCE8B2",  # amber
    "Overpacing": "C9DAF8",  # blue
    "On track": "D9EAD3",  # green
    "Not started": "EEEEEE",  # grey
    "Ended": "EEEEEE",
}

# Order rows so the most urgent campaigns are at the top.
STATUS_ORDER = ["At risk", "Underpacing", "Overpacing", "On track", "Not started", "Ended"]

# Friendlier column headers for the Excel sheet.
HEADERS = {
    "campaign_id": "Campaign ID",
    "campaign_name": "Campaign",
    "advertiser": "Advertiser",
    "format": "Format",
    "start_date": "Start",
    "end_date": "End",
    "booked_impressions": "Booked",
    "flight_days": "Flight days",
    "days_elapsed": "Days elapsed",
    "days_remaining": "Days left",
    "delivered": "Delivered",
    "expected_to_date": "Expected to date",
    "pacing_pct": "Pacing %",
    "run_rate": "Run rate (7d)",
    "projected_total": "Projected total",
    "projected_pct": "Projected %",
    "status": "Status",
}


def sort_by_urgency(report: pd.DataFrame) -> pd.DataFrame:
    """Most urgent status first; within a status, the worst projection first."""
    rank = report["status"].map({status: i for i, status in enumerate(STATUS_ORDER)})
    return report.assign(_rank=rank).sort_values(["_rank", "projected_pct"]).drop(columns="_rank")


def write_excel(report: pd.DataFrame, path) -> None:
    """Save the report as a formatted Excel sheet (path can also be an in-memory buffer)."""
    columns = ["status"] + [c for c in HEADERS if c != "status"]  # status first: it's what people scan for
    sheet = report[columns].rename(columns=HEADERS)

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        sheet.to_excel(writer, sheet_name="Pacing", index=False)
        ws = writer.sheets["Pacing"]

        ws.freeze_panes = "B2"  # keep header row and status column visible when scrolling
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True)

        for col_idx, name in enumerate(sheet.columns, start=1):
            letter = get_column_letter(col_idx)
            ws.column_dimensions[letter].width = max(12, len(name) + 2)
            for cell in ws[letter][1:]:
                if name.endswith("%"):
                    cell.number_format = "0.0%"
                elif name in {"Booked", "Delivered", "Expected to date", "Run rate (7d)", "Projected total"}:
                    cell.number_format = "#,##0"
        ws.column_dimensions["C"].width = 34  # campaign name

        for cell in ws["A"][1:]:  # status column
            colour = STATUS_COLOURS.get(cell.value)
            if colour:
                cell.fill = PatternFill("solid", start_color=colour)


def build_chart(row: pd.Series, delivery: pd.DataFrame, as_of=config.AS_OF) -> plt.Figure:
    """Cumulative delivery vs the ideal even line, plus the projection to the end date."""
    own = delivery[(delivery["campaign_id"] == row.campaign_id) & (delivery["date"] < pd.Timestamp(as_of))]
    own = own.sort_values("date")
    start, end = pd.Timestamp(row.start_date), pd.Timestamp(row.end_date)

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=200)
    ax.plot([start, end], [0, row.booked_impressions], color="#9AA0A6", linestyle="--", label="Even delivery target")
    ax.plot(own["date"], own["impressions"].cumsum(), color="#1F4E79", linewidth=2.2, label="Delivered")
    if row.days_remaining > 0 and len(own):
        last_day = own["date"].iloc[-1]
        ax.plot([last_day, end], [row.delivered, row.projected_total], color="#C0504D", linestyle=":",
                linewidth=2, label="Projected at current run rate")
    ax.axhline(row.booked_impressions, color="#9AA0A6", linewidth=0.8)

    ax.set_title(f"{row.campaign_name}  ·  {row.status}", loc="left", fontsize=11)
    ax.set_ylabel("Cumulative impressions")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1e6:.1f}M"))
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig


def plot_campaign(row: pd.Series, delivery: pd.DataFrame, path: Path, as_of=config.AS_OF) -> None:
    """Save the campaign chart as a PNG file."""
    fig = build_chart(row, delivery, as_of)
    fig.savefig(path)
    plt.close(fig)


def print_summary(report: pd.DataFrame, as_of=config.AS_OF) -> None:
    print(f"Pacing report as of {as_of} — {len(report)} campaigns")
    print(report["status"].value_counts().reindex(STATUS_ORDER).dropna().astype(int).rename_axis(None).to_string())
    flagged = report[report["status"].isin(FLAGGED)]
    if flagged.empty:
        print("\nNothing needs attention today.")
        return
    print("\nNeeds attention:")
    for r in flagged.itertuples():
        print(f"  {r.campaign_id}  {r.status:<12} pacing {r.pacing_pct:6.1%}  "
              f"projected {r.projected_pct:6.1%}  {r.campaign_name}")


def main() -> None:
    data_dir, as_of, _ = config.active_dataset()
    campaigns, delivery = load_data(data_dir)
    report = sort_by_urgency(compute_pacing(campaigns, delivery, as_of))

    charts_dir = OUTPUT_DIR / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    excel_path = OUTPUT_DIR / f"pacing_report_{as_of}.xlsx"

    write_excel(report, excel_path)
    for _, row in report[report["status"].isin(FLAGGED)].iterrows():
        plot_campaign(row, delivery, charts_dir / f"{row.campaign_id}.png", as_of)

    print_summary(report, as_of)
    print(f"\nSaved {excel_path.relative_to(OUTPUT_DIR.parent)} and charts in output/charts/")


if __name__ == "__main__":
    main()
