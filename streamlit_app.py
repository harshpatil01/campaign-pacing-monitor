"""Interactive web demo of the pacing monitor.

Run locally:   streamlit run streamlit_app.py
It reuses the same pacing logic as the command-line report, so the demo and
the Excel report always agree. Everything below is presentation (CSS and HTML
helpers); nothing here changes how pacing or status is calculated.
"""

from html import escape
from io import BytesIO

import altair as alt
import pandas as pd
import streamlit as st

from pacing import config
from pacing.pacing import compute_pacing, load_data
from pacing.report import FLAGGED, STATUS_ORDER, sort_by_urgency, write_excel

st.set_page_config(page_title="Campaign Pacing Monitor", page_icon="📊", layout="wide")

# --- Theme -------------------------------------------------------------------
# Two palettes so the custom HTML matches Streamlit's light or dark mode.
LIGHT = {
    "bg": "#F6F7F9", "card": "#FFFFFF", "border": "#E3E6EB", "text": "#1B2333", "muted": "#667085",
    "header": "#1F2A44", "track": "#ECEEF2",
}
DARK = {
    "bg": "#0F1420", "card": "#171E2D", "border": "#283247", "text": "#E6E9EF", "muted": "#98A2B3",
    "header": "#141B2B", "track": "#283247",
}
# Status colours: (solid colour for bars/edges, soft background for pills)
STATUS_STYLE = {
    "At risk": ("#C2453D", "rgba(194,69,61,0.12)"),
    "Underpacing": ("#C98A1B", "rgba(201,138,27,0.14)"),
    "Overpacing": ("#2F6DB5", "rgba(47,109,181,0.12)"),
    "On track": ("#2E8555", "rgba(46,133,85,0.12)"),
    "Not started": ("#7C8595", "rgba(124,133,149,0.14)"),
    "Ended": ("#7C8595", "rgba(124,133,149,0.14)"),
}

dark_mode = getattr(getattr(st.context, "theme", None), "type", "light") == "dark"
C = DARK if dark_mode else LIGHT


def inject_css() -> None:
    st.markdown(
        f"""
<style>
  .stApp {{ background: {C['bg']}; }}
  header[data-testid="stHeader"] {{ background: transparent; }}
  .block-container {{ padding-top: 1.2rem; max-width: 1280px; }}
  .pm-topbar {{ background: {C['header']}; color: #fff; border-radius: 10px; padding: 12px 18px;
               display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }}
  .pm-topbar b {{ font-size: 15px; letter-spacing: .2px; }}
  .pm-topbar .meta {{ font-size: 13px; opacity: .9; }}
  .pm-badge {{ border: 1px solid rgba(255,255,255,.35); border-radius: 4px; padding: 2px 7px;
              font-size: 11px; letter-spacing: .6px; margin-left: 10px; }}
  .pm-title {{ color: {C['text']}; font-size: 26px; font-weight: 650; margin: 0; }}
  .pm-sub {{ color: {C['muted']}; font-size: 14px; margin: 2px 0 16px; }}
  .pm-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin-bottom: 18px; }}
  .pm-card {{ background: {C['card']}; border: 1px solid {C['border']}; border-left: 4px solid var(--edge);
             border-radius: 8px; padding: 12px 14px; }}
  .pm-card .label {{ color: {C['muted']}; font-size: 11px; letter-spacing: .7px; text-transform: uppercase; }}
  .pm-card .value {{ color: {C['text']}; font-size: 28px; font-weight: 650; line-height: 1.25; }}
  .pm-card .hint {{ color: {C['muted']}; font-size: 12px; }}
  .pm-strip {{ display: flex; height: 7px; border-radius: 4px; overflow: hidden; gap: 2px; margin: 6px 0 6px; }}
  .pm-legend {{ color: {C['muted']}; font-size: 12px; display: flex; flex-wrap: wrap; gap: 14px; margin-bottom: 10px; }}
  .pm-dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 5px; }}
  .pm-tablewrap {{ background: {C['card']}; border: 1px solid {C['border']}; border-radius: 8px; overflow-x: auto; }}
  table.pm {{ width: 100%; border-collapse: collapse; font-size: 13.5px; color: {C['text']}; }}
  table.pm th {{ color: {C['muted']}; font-size: 11px; font-weight: 600; letter-spacing: .6px; text-transform: uppercase;
                text-align: left; padding: 10px 12px; border-bottom: 1px solid {C['border']}; white-space: nowrap; }}
  table.pm td {{ padding: 9px 12px; border-bottom: 1px solid {C['border']}; white-space: nowrap; vertical-align: middle; }}
  table.pm tr:last-child td {{ border-bottom: none; }}
  table.pm, table.pm th, table.pm td {{ border-left: none !important; border-right: none !important; border-top: none !important; }}
  table.pm {{ border: none !important; }}
  table.pm .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  table.pm .adv {{ color: {C['muted']}; font-size: 12px; }}
  .pm-pill {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; font-weight: 500; }}
  .pm-bar {{ display: inline-block; position: relative; width: 64px; height: 6px; border-radius: 3px;
            background: {C['track']}; vertical-align: middle; margin-right: 8px; }}
  .pm-bar span {{ position: absolute; left: 0; top: 0; bottom: 0; border-radius: 3px; }}
  .pm-bar i {{ position: absolute; left: calc(100% / 1.5); top: -3px; bottom: -3px; width: 1px; background: {C['muted']}; }}
  .pm-footer {{ color: {C['muted']}; font-size: 12px; margin-top: 28px; text-align: center; }}
  .pm-footer a {{ color: {C['muted']}; }}
</style>
""",
        unsafe_allow_html=True,
    )


@st.cache_data
def get_report(data_dir, as_of) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load the synthetic data and run the monitor once per report date; Streamlit caches the result."""
    campaigns, delivery = load_data(data_dir)
    report = sort_by_urgency(compute_pacing(campaigns, delivery, as_of))
    return report, delivery


# --- Small HTML helpers ------------------------------------------------------
def pill(status: str) -> str:
    solid, soft = STATUS_STYLE[status]
    return f'<span class="pm-pill" style="color:{solid};background:{soft}">{escape(status)}</span>'


def pacing_bar(pct, status: str) -> str:
    """Bar scaled so 150% fills it; the tick marks 100% (on target)."""
    if pd.isna(pct):
        return f'<span class="pm-bar"><i></i></span>–'
    width = min(pct / 1.5, 1) * 100
    return (f'<span class="pm-bar"><span style="width:{width:.0f}%;background:{STATUS_STYLE[status][0]}"></span>'
            f'<i></i></span>{pct:.1%}')


def sparkline(values: list[int], colour: str) -> str:
    """Tiny inline SVG line of daily impressions."""
    if len(values) < 2:
        return "–"
    w, h = 72, 20
    top = max(values) or 1
    step = w / (len(values) - 1)
    points = " ".join(f"{i * step:.1f},{h - 2 - (v / top) * (h - 4):.1f}" for i, v in enumerate(values))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<polyline fill="none" stroke="{colour}" stroke-width="1.4" points="{points}"/></svg>')


def kpi(label: str, value: str, hint: str, edge: str) -> str:
    return (f'<div class="pm-card" style="--edge:{edge}"><div class="label">{label}</div>'
            f'<div class="value">{value}</div><div class="hint">{hint}</div></div>')


# --- Page ----------------------------------------------------------------------
inject_css()
DATA_DIR, AS_OF, IS_LIVE = config.active_dataset()  # simulated live data if present, else the fixed set
report, delivery = get_report(DATA_DIR, AS_OF)
counts = report["status"].value_counts()
live = report[~report["status"].isin(["Not started", "Ended"])]

st.markdown(
    f'<div class="pm-topbar"><b>Campaign Pacing Monitor</b>'
    f'<span class="meta">Report date <b>{AS_OF:%d %b %Y}</b><span class="pm-badge">{"SIMULATED LIVE DATA" if IS_LIVE else "SYNTHETIC DATA"}</span></span></div>'
    '<div class="pm-title">Campaign delivery</div>'
    '<p class="pm-sub">Which campaigns will miss their booked impressions, and which are delivering too fast.</p>',
    unsafe_allow_html=True,
)

booked_live, projected_live = live["booked_impressions"].sum(), live["projected_total"].sum()
cards = [
    kpi("Total campaigns", str(len(report)),
        f"{len(live)} live · {counts.get('Not started', 0)} upcoming · {counts.get('Ended', 0)} ended", C["header"]),
    kpi("Need attention", str(int(counts.reindex(FLAGGED).fillna(0).sum())), f"of {len(live)} live campaigns", "#C98A1B"),
    kpi("At risk", str(counts.get("At risk", 0)), "projected under 90%", STATUS_STYLE["At risk"][0]),
    kpi("On track", str(counts.get("On track", 0)), "pacing 95%–110%", STATUS_STYLE["On track"][0]),
    kpi("Projected vs booked", f"{projected_live / booked_live:.1%}",
        f"{projected_live:,.0f} of {booked_live:,.0f} (live)", STATUS_STYLE["Overpacing"][0]),
]
st.markdown(f'<div class="pm-cards">{"".join(cards)}</div>', unsafe_allow_html=True)

# Status strip: one segment per campaign status, sized by count.
segments = "".join(
    f'<div style="flex:{counts[s]};background:{STATUS_STYLE[s][0]}"></div>' for s in STATUS_ORDER if counts.get(s, 0)
)
legend = "".join(
    f'<span><span class="pm-dot" style="background:{STATUS_STYLE[s][0]}"></span>{s} <b>{counts.get(s, 0)}</b></span>'
    for s in STATUS_ORDER
)

# --- Filters -------------------------------------------------------------------
f1, f2, f3 = st.columns([2, 1, 1])
search = f1.text_input("Search", placeholder="Search campaign or advertiser", label_visibility="collapsed")
status_pick = f2.selectbox("Status", ["All statuses"] + STATUS_ORDER, label_visibility="collapsed")
format_pick = f3.selectbox("Format", ["All formats"] + sorted(report["format"].unique()), label_visibility="collapsed")

view = report
if search:
    q = search.lower()
    view = view[view["campaign_name"].str.lower().str.contains(q, regex=False)
                | view["advertiser"].str.lower().str.contains(q, regex=False)]
if status_pick != "All statuses":
    view = view[view["status"] == status_pick]
if format_pick != "All formats":
    view = view[view["format"] == format_pick]

st.markdown(f'<div class="pm-strip">{segments}</div><div class="pm-legend">{legend}</div>', unsafe_allow_html=True)

# --- Campaign table --------------------------------------------------------------
daily = {cid: g.sort_values("date")["impressions"].tolist()
         for cid, g in delivery[delivery["date"] < pd.Timestamp(AS_OF)].groupby("campaign_id")}

rows = []
for r in view.itertuples():
    rows.append(
        "<tr>"
        f"<td>{pill(r.status)}</td>"
        f"<td>{escape(r.campaign_name)}<br><span class='adv'>{escape(r.advertiser)}</span></td>"
        f"<td>{escape(r.format)}</td>"
        f"<td class='num'>{r.booked_impressions:,.0f}</td>"
        f"<td class='num'>{r.delivered:,.0f}</td>"
        f"<td>{pacing_bar(r.pacing_pct, r.status)}</td>"
        f"<td class='num'>{r.projected_pct:.1%}</td>"
        f"<td>{sparkline(daily.get(r.campaign_id, []), C['muted'])}</td>"
        f"<td class='num'>{r.days_remaining}</td>"
        "</tr>"
    )
header = ("<tr><th>Status</th><th>Campaign</th><th>Format</th><th class='num'>Booked</th>"
          "<th class='num'>Delivered</th><th>Pacing %</th><th class='num'>Projected %</th>"
          "<th>Daily imps</th><th class='num'>Days left</th></tr>")
body = "".join(rows) or "<tr><td colspan='9' style='text-align:center;padding:24px'>No campaigns match these filters.</td></tr>"
st.markdown(f'<div class="pm-tablewrap"><table class="pm">{header}{body}</table></div>', unsafe_allow_html=True)

buffer = BytesIO()
write_excel(report, buffer)
st.download_button("Download Excel report", buffer.getvalue(), file_name=f"pacing_report_{AS_OF}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# --- Delivery detail ---------------------------------------------------------------
st.markdown('<div class="pm-title" style="font-size:19px;margin-top:22px">Delivery detail</div>', unsafe_allow_html=True)
chartable = report[report["status"] != "Not started"]
labels = {f"{r.campaign_name}  ·  {r.status}": r.campaign_id for r in chartable.itertuples()}
choice = st.selectbox("Campaign", list(labels), label_visibility="collapsed")
row = report[report["campaign_id"] == labels[choice]].iloc[0]

left, right = st.columns([3, 1])
with left:
    own = delivery[(delivery["campaign_id"] == row.campaign_id) & (delivery["date"] < pd.Timestamp(AS_OF))]
    own = own.sort_values("date").assign(value=lambda d: d["impressions"].cumsum(), series="Delivered")
    start, end = pd.Timestamp(row.start_date), pd.Timestamp(row.end_date)
    lines = [own[["date", "value", "series"]],
             pd.DataFrame({"date": [start, end], "value": [0, row.booked_impressions], "series": "Even target"})]
    if row.days_remaining > 0 and len(own):
        lines.append(pd.DataFrame({"date": [own["date"].iloc[-1], end],
                                   "value": [row.delivered, row.projected_total], "series": "Projected"}))
    chart_df = pd.concat(lines)
    colour = alt.Scale(domain=["Delivered", "Even target", "Projected"],
                       range=[C["header"] if not dark_mode else "#8FB3E8", C["muted"], STATUS_STYLE["At risk"][0]])
    dash = alt.Scale(domain=["Delivered", "Even target", "Projected"], range=[[1, 0], [6, 4], [2, 3]])
    chart = (
        alt.Chart(chart_df)
        .mark_line(strokeWidth=2.2)
        .encode(
            x=alt.X("date:T", title=None),
            y=alt.Y("value:Q", title="Cumulative impressions", axis=alt.Axis(format="~s")),
            color=alt.Color("series:N", scale=colour, legend=alt.Legend(orient="top", title=None)),
            strokeDash=alt.StrokeDash("series:N", scale=dash, legend=None),
            tooltip=[alt.Tooltip("series:N", title=""), alt.Tooltip("date:T"), alt.Tooltip("value:Q", format=",.0f")],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")
with right:
    pacing_text = "–" if pd.isna(row.pacing_pct) else f"{row.pacing_pct:.1%}"
    st.markdown(
        kpi("Status", pill(row.status), f"{row.format} · {row.days_remaining} days left", STATUS_STYLE[row.status][0])
        + "<div style='height:10px'></div>"
        + kpi("Pacing", pacing_text, f"{row.delivered:,.0f} of {row.expected_to_date:,.0f} expected", C["header"])
        + "<div style='height:10px'></div>"
        + kpi("Projected", f"{row.projected_pct:.1%}", f"{row.projected_total:,.0f} of {row.booked_impressions:,.0f} booked",
              STATUS_STYLE["Overpacing"][0]),
        unsafe_allow_html=True,
    )

with st.expander("How the status is decided"):
    st.markdown(
        """
- **Pacing %** = delivered ÷ what should have been delivered by now (even delivery across the flight)
- **Projected %** = (delivered + 7-day run rate × days left) ÷ booked
- Rules, in order: Not started → Ended → **Overpacing** (pacing > 110%) →
  **At risk** (projected < 90%) → **Underpacing** (pacing < 95%) → On track
"""
    )

st.markdown(
    '<div class="pm-footer">Pacing logic in Python · '
    '<a href="https://github.com/harshpatil01/campaign-pacing-monitor">Source on GitHub</a> · '
    f'{"Simulated live data, regenerated daily" if IS_LIVE else "Fully synthetic data"}</div>',
    unsafe_allow_html=True,
)
