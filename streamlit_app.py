"""Interactive web demo of the pacing monitor.

Run locally:   streamlit run streamlit_app.py
It reuses the same pacing logic and charts as the command-line report,
so the demo and the Excel report always agree.
"""

from io import BytesIO

import pandas as pd
import streamlit as st

from pacing import config
from pacing.pacing import compute_pacing, load_data
from pacing.report import FLAGGED, STATUS_COLOURS, STATUS_ORDER, build_chart, sort_by_urgency, write_excel

st.set_page_config(page_title="Campaign Pacing Monitor", layout="wide")


@st.cache_data
def get_report() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load the synthetic data and run the monitor once; Streamlit caches the result."""
    campaigns, delivery = load_data()
    report = sort_by_urgency(compute_pacing(campaigns, delivery, config.AS_OF))
    return report, delivery


report, delivery = get_report()

# --- Header ----------------------------------------------------------------
st.title("Campaign Pacing Monitor")
st.write(
    f"Daily check of whether ad campaigns will deliver their booked impressions. "
    f"Report date **{config.AS_OF:%d %b %Y}**, fully synthetic data. "
    "[Source code on GitHub](https://github.com/harshpatil01/campaign-pacing-monitor)"
)

# --- Summary tiles -----------------------------------------------------------
counts = report["status"].value_counts()
cols = st.columns(4)
cols[0].metric("Campaigns", len(report))
cols[1].metric("Need attention", int(counts.reindex(FLAGGED).fillna(0).sum()))
cols[2].metric("At risk", int(counts.get("At risk", 0)))
cols[3].metric("On track", int(counts.get("On track", 0)))

# --- Pacing table ------------------------------------------------------------
st.subheader("Pacing by campaign")
selected = st.multiselect("Show statuses", STATUS_ORDER, default=STATUS_ORDER)
view = report[report["status"].isin(selected)]

table = view[["status", "campaign_id", "campaign_name", "format", "booked_impressions", "delivered",
              "pacing_pct", "run_rate", "projected_pct", "days_remaining"]].rename(columns={
    "status": "Status", "campaign_id": "ID", "campaign_name": "Campaign", "format": "Format",
    "booked_impressions": "Booked", "delivered": "Delivered", "pacing_pct": "Pacing %",
    "run_rate": "Run rate (7d)", "projected_pct": "Projected %", "days_remaining": "Days left",
})
# Format numbers as text for display ("–" where pacing is undefined, e.g. not started).
for col in ["Booked", "Delivered", "Run rate (7d)"]:
    table[col] = table[col].map("{:,.0f}".format)
for col in ["Pacing %", "Projected %"]:
    table[col] = table[col].map(lambda v: "–" if pd.isna(v) else f"{v:.1%}")
styled = table.style.map(
    lambda s: f"background-color: #{STATUS_COLOURS.get(s, 'FFFFFF')}; color: #1a1a1a", subset=["Status"]
)
st.dataframe(styled, hide_index=True, width="stretch", height=(len(table) + 1) * 35 + 3)

buffer = BytesIO()
write_excel(report, buffer)
st.download_button("Download Excel report", buffer.getvalue(),
                   file_name=f"pacing_report_{config.AS_OF}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# --- Campaign chart ----------------------------------------------------------
st.subheader("Delivery vs target")
live = report[~report["status"].isin(["Not started"])]
labels = {f"{r.campaign_id} · {r.campaign_name} ({r.status})": r.campaign_id for r in live.itertuples()}
choice = st.selectbox("Campaign", list(labels))
row = report[report["campaign_id"] == labels[choice]].iloc[0]
st.pyplot(build_chart(row, delivery))

# --- How it works ------------------------------------------------------------
with st.expander("How the status is decided"):
    st.markdown(
        """
- **Pacing %** = delivered ÷ what should have been delivered by now (even delivery across the flight)
- **Projected %** = (delivered + 7-day run rate × days left) ÷ booked
- Rules, in order: Not started → Ended → **Overpacing** (pacing > 110%) →
  **At risk** (projected < 90%) → **Underpacing** (pacing < 95%) → On track
"""
    )
