"""Daily pacing alert: an email digest plus a Teams/Slack card for flagged campaigns.

Run from the repo root:
    python -m pacing.alerts            # dry run (default): writes previews, sends nothing
    python -m pacing.alerts --send     # also sends, but only to the channels that are configured

Dry run writes to output/alerts/:
    email.html           the HTML email exactly as it would be sent
    teams_card.json      Microsoft Teams Adaptive Card payload
    slack_message.json   Slack Block Kit payload
    summary.md           the plain-language summary and run details

Sending is off unless it is asked for AND configured through environment
variables (nothing secret is ever read from a file in the repo):
    email   SMTP_USER, SMTP_PASSWORD (e.g. a Gmail app password), ALERT_RECIPIENTS (comma-separated)
    Teams   TEAMS_WEBHOOK_URL   (a Teams "Workflows" incoming webhook)
    Slack   SLACK_WEBHOOK_URL
    AI      ANTHROPIC_API_KEY   (optional; without it a fixed template writes the summary)

The pacing numbers and statuses come from pacing.pacing, unchanged. The AI only
words the summary, and its answer is checked against those numbers before use.
"""

import argparse
import html
import io
import json
import logging
import os
import re
import smtplib
import tomllib
import urllib.request
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from pacing import config
from pacing.pacing import compute_pacing, load_data
from pacing.report import STATUS_COLOURS, sort_by_urgency, write_excel

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "alerts.toml"
OUTPUT_DIR = ROOT / "output" / "alerts"

log = logging.getLogger("pacing.alerts")

# Darker text colour to pair with each soft status fill from the Excel report.
STATUS_TEXT = {
    "At risk": "#9B2C25",
    "Underpacing": "#8A5A00",
    "Overpacing": "#1F4E8C",
    "On track": "#22663F",
    "Not started": "#555555",
    "Ended": "#555555",
}


@dataclass
class Alert:
    """Everything the email and chat messages need, worked out once."""

    as_of: str
    as_of_date: object
    total: int
    counts: dict
    flagged: pd.DataFrame
    report: pd.DataFrame
    dashboard_url: str
    subject_prefix: str
    summary: list[str] = field(default_factory=list)
    summary_source: str = "template"  # "ai" or "template"

    @property
    def subject(self) -> str:
        if self.flagged.empty:
            return f"{self.subject_prefix} {self.as_of}: all {self.total} campaigns on track"
        parts = [f"{n} {s.lower()}" for s, n in self.counts.items() if n and s in set(self.flagged["status"])]
        return f"{self.subject_prefix} {self.as_of}: " + ", ".join(parts)


# ---------------------------------------------------------------- settings


def load_settings(path: Path = CONFIG_PATH) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


# ---------------------------------------------------------------- build


def build_alert(report: pd.DataFrame, settings: dict, as_of=config.AS_OF) -> Alert:
    statuses = settings["alert"]["statuses"]
    report = sort_by_urgency(report)
    flagged = report[report["status"].isin(statuses)].reset_index(drop=True)
    counts = report["status"].value_counts().to_dict()
    return Alert(
        as_of=pd.Timestamp(as_of).strftime("%d %b %Y"),
        as_of_date=as_of,
        total=len(report),
        counts=counts,
        flagged=flagged,
        report=report,
        dashboard_url=settings["alert"]["dashboard_url"],
        subject_prefix=settings["alert"]["subject_prefix"],
    )


def pct(value) -> str:
    return "–" if pd.isna(value) else f"{value:.1%}"


# ---------------------------------------------------------------- summary


def template_summary(alert: Alert) -> list[str]:
    """Rule-based summary: always available, no API needed."""
    if alert.flagged.empty:
        return [f"All {alert.total} campaigns are on track or not live. No action needed today."]
    lines = []
    for r in alert.flagged.itertuples():
        if r.status == "At risk":
            gap = r.booked_impressions - r.projected_total
            lines.append(
                f"{r.campaign_id} {r.campaign_name}: projected to finish at {pct(r.projected_pct)} of booked "
                f"(about {gap:,.0f} impressions short) with {r.days_remaining} days left. Raise delivery or plan a make-good."
            )
        elif r.status == "Overpacing":
            lines.append(
                f"{r.campaign_id} {r.campaign_name}: pacing at {pct(r.pacing_pct)}. Cap daily delivery so it "
                f"does not run out before its end date."
            )
        else:
            lines.append(
                f"{r.campaign_id} {r.campaign_name}: pacing at {pct(r.pacing_pct)} but projected to recover "
                f"({pct(r.projected_pct)}). Keep watching."
            )
    return lines


def facts_for_ai(alert: Alert) -> str:
    """The only data the AI sees: the flagged rows, already calculated."""
    cols = ["campaign_id", "campaign_name", "format", "status", "booked_impressions", "delivered",
            "pacing_pct", "projected_pct", "projected_total", "days_remaining"]
    rows = alert.flagged[cols].copy()
    rows["pacing_pct"] = rows["pacing_pct"].map(pct)
    rows["projected_pct"] = rows["projected_pct"].map(pct)
    return rows.to_csv(index=False)


AI_INSTRUCTIONS = """You write the summary at the top of a daily ad-campaign pacing alert for an ad operations team.
Below is a CSV of the campaigns that were flagged today. The statuses and numbers are final.

Write at most {max_bullets} bullet points, most urgent first. Each bullet:
- starts with the campaign ID (for example C005), then says what is wrong and the one action to take today
- uses only numbers that appear in the CSV, written exactly as they appear there
- is one sentence, plain English, no jargon beyond normal ad-ops terms

Return only the bullet lines, each starting with "- ". No heading, no closing remarks.

Report date: {as_of}

{facts}"""


def validate_ai_summary(lines: list[str], alert: Alert, max_bullets: int) -> list[str]:
    """Reject the AI text unless it sticks to the report. Returns a list of problems (empty = OK)."""
    problems = []
    if not lines:
        return ["empty answer"]
    if len(lines) > max_bullets:
        problems.append(f"{len(lines)} bullets, limit is {max_bullets}")
    flagged_ids = set(alert.flagged["campaign_id"])
    allowed_pcts = {pct(v) for col in ("pacing_pct", "projected_pct") for v in alert.flagged[col]}
    for line in lines:
        ids = set(re.findall(r"\bC\d{3}\b", line))
        if not ids:
            problems.append(f"no campaign ID in: {line!r}")
        if ids - flagged_ids:
            problems.append(f"names a campaign that is not flagged: {sorted(ids - flagged_ids)}")
        for p in re.findall(r"\d+(?:\.\d+)?%", line):
            if p not in allowed_pcts:
                problems.append(f"percentage {p} is not in the report")
    return problems


def ai_summary(alert: Alert, settings: dict) -> list[str] | None:
    """Ask Claude for the summary. Returns None (so the template is used) on any problem."""
    ai = settings["ai"]
    if not ai.get("enabled") or not os.environ.get("ANTHROPIC_API_KEY"):
        log.info("AI summary skipped (disabled or no ANTHROPIC_API_KEY); using template")
        return None
    if alert.flagged.empty:
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(timeout=60.0)
        prompt = AI_INSTRUCTIONS.format(max_bullets=ai["max_bullets"], as_of=alert.as_of, facts=facts_for_ai(alert))
        response = client.messages.create(
            model=ai["model"],
            max_tokens=2000,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as exc:  # network, auth, rate limit, missing package: never block the alert
        log.warning("AI summary failed (%s); using template", type(exc).__name__)
        return None

    if response.stop_reason != "end_turn":
        log.warning("AI summary stopped early (%s); using template", response.stop_reason)
        return None
    text = "".join(b.text for b in response.content if b.type == "text")
    lines = [ln.strip()[2:].strip() for ln in text.splitlines() if ln.strip().startswith("- ")]
    problems = validate_ai_summary(lines, alert, ai["max_bullets"])
    if problems:
        log.warning("AI summary rejected (%s); using template", "; ".join(problems))
        return None
    log.info("AI summary accepted (%d bullets, model %s)", len(lines), ai["model"])
    return lines


def add_summary(alert: Alert, settings: dict) -> Alert:
    lines = ai_summary(alert, settings)
    alert.summary, alert.summary_source = (lines, "ai") if lines else (template_summary(alert), "template")
    return alert


# ---------------------------------------------------------------- render


def render_email_html(alert: Alert) -> str:
    """Email-safe HTML: tables and inline styles only, so it looks right in Outlook and Gmail."""
    e = html.escape
    navy, border, muted = "#1F2A44", "#E3E6EC", "#5F6B7A"

    def pill(status):
        bg, fg = "#" + STATUS_COLOURS.get(status, "EEEEEE"), STATUS_TEXT.get(status, "#333")
        return (f'<span style="background:{bg};color:{fg};padding:2px 8px;border-radius:4px;'
                f'font-size:12px;white-space:nowrap">{e(status)}</span>')

    kpis = [("Campaigns", alert.total), ("Need attention", len(alert.flagged)),
            ("At risk", alert.counts.get("At risk", 0)), ("On track", alert.counts.get("On track", 0))]
    kpi_cells = "".join(
        f'<td style="padding:12px 14px;border:1px solid {border};border-radius:6px;background:#fff">'
        f'<div style="font-size:11px;color:{muted};text-transform:uppercase;letter-spacing:.5px">{e(k)}</div>'
        f'<div style="font-size:22px;font-weight:600;color:{navy}">{v}</div></td><td style="width:8px"></td>'
        for k, v in kpis
    )

    source = "AI-written from the report numbers, checked automatically" if alert.summary_source == "ai" \
        else "Rule-based summary"
    bullets = "".join(f'<li style="margin:0 0 6px">{e(s)}</li>' for s in alert.summary)

    th = f'style="text-align:left;padding:8px 10px;font-size:11px;color:{muted};text-transform:uppercase;border-bottom:1px solid {border}"'
    thr = th.replace("text-align:left", "text-align:right")
    td = f'style="padding:8px 10px;border-bottom:1px solid {border};font-size:13px"'
    tdr = td.replace('style="', 'style="text-align:right;')
    rows = "".join(
        f"<tr><td {td}>{pill(r.status)}</td>"
        f"<td {td}><b>{e(r.campaign_name)}</b><br><span style='color:{muted};font-size:12px'>{e(r.campaign_id)} · {e(r.advertiser)} · {e(r.format)}</span></td>"
        f"<td {tdr}>{r.booked_impressions:,.0f}</td><td {tdr}>{r.delivered:,.0f}</td>"
        f"<td {tdr}>{pct(r.pacing_pct)}</td><td {tdr}>{pct(r.projected_pct)}</td><td {tdr}>{r.days_remaining}</td></tr>"
        for r in alert.flagged.itertuples()
    )
    table = (
        f'<table cellpadding="0" cellspacing="0" width="100%" style="border-collapse:collapse;background:#fff;border:1px solid {border}">'
        f"<tr><th {th}>Status</th><th {th}>Campaign</th><th {thr}>Booked</th><th {thr}>Delivered</th>"
        f"<th {thr}>Pacing</th><th {thr}>Projected</th><th {thr}>Days left</th></tr>{rows}</table>"
        if not alert.flagged.empty else
        f'<p style="font-size:14px">Nothing needs attention today.</p>'
    )

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(alert.subject)}</title></head>
<body style="margin:0;padding:0;background:#F4F6F9;font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#1C2430">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#F4F6F9"><tr><td align="center" style="padding:24px 12px">
<table width="680" cellpadding="0" cellspacing="0" style="max-width:680px;width:100%">
  <tr><td style="background:{navy};color:#fff;padding:16px 20px;border-radius:8px 8px 0 0">
    <div style="font-size:16px;font-weight:600">Campaign Pacing Monitor</div>
    <div style="font-size:13px;opacity:.85">Daily pacing alert · report date {e(alert.as_of)}</div>
  </td></tr>
  <tr><td style="padding:18px 0 6px"><table cellpadding="0" cellspacing="0"><tr>{kpi_cells}</tr></table></td></tr>
  <tr><td style="padding:12px 0">
    <div style="background:#fff;border:1px solid {border};border-left:4px solid {navy};padding:14px 18px;border-radius:6px">
      <div style="font-size:13px;font-weight:600;margin-bottom:8px">What needs action today</div>
      <ul style="margin:0;padding-left:18px;font-size:14px;line-height:1.45">{bullets}</ul>
      <div style="font-size:11px;color:{muted};margin-top:8px">{e(source)}</div>
    </div>
  </td></tr>
  <tr><td style="padding:6px 0 14px">{table}</td></tr>
  <tr><td style="padding:4px 0 18px">
    <a href="{e(alert.dashboard_url)}" style="background:{navy};color:#fff;text-decoration:none;padding:10px 16px;border-radius:6px;font-size:13px;display:inline-block">Open the dashboard</a>
    <span style="font-size:12px;color:{muted};padding-left:10px">Full report attached as Excel.</span>
  </td></tr>
  <tr><td style="font-size:11px;color:{muted};border-top:1px solid {border};padding-top:10px">
    Pacing % = delivered ÷ expected to date. Projected % = (delivered + 7-day run rate × days left) ÷ booked.
    Sent by the campaign pacing monitor. Portfolio demo on synthetic data.
  </td></tr>
</table></td></tr></table>
</body></html>"""


def render_teams_card(alert: Alert) -> dict:
    """Adaptive Card wrapped the way a Teams Workflows webhook expects it."""
    facts = [{"title": r.campaign_id, "value": f"{r.status} · pacing {pct(r.pacing_pct)} · projected {pct(r.projected_pct)}"}
             for r in alert.flagged.itertuples()]
    body = [
        {"type": "TextBlock", "text": alert.subject, "weight": "Bolder", "size": "Medium", "wrap": True},
        {"type": "TextBlock", "text": "\n".join(f"- {s}" for s in alert.summary), "wrap": True},
    ]
    if facts:
        body.append({"type": "FactSet", "facts": facts})
    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": [{"type": "Action.OpenUrl", "title": "Open dashboard", "url": alert.dashboard_url}],
    }
    return {"type": "message",
            "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card}]}


def render_slack_message(alert: Alert) -> dict:
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": alert.subject[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(f"• {s}" for s in alert.summary)}},
        {"type": "actions", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": "Open dashboard"}, "url": alert.dashboard_url}]},
    ]
    return {"text": alert.subject, "blocks": blocks}


def render_summary_md(alert: Alert) -> str:
    lines = [f"## {alert.subject}", "", f"Summary source: **{alert.summary_source}**", ""]
    lines += [f"- {s}" for s in alert.summary]
    if not alert.flagged.empty:
        lines += ["", "| Status | Campaign | Pacing | Projected | Days left |", "|---|---|---:|---:|---:|"]
        lines += [f"| {r.status} | {r.campaign_name} | {pct(r.pacing_pct)} | {pct(r.projected_pct)} | {r.days_remaining} |"
                  for r in alert.flagged.itertuples()]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- deliver


def build_email(alert: Alert, sender: str, recipients: list[str], attach_excel: bool) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = alert.subject, sender, ", ".join(recipients)
    msg.set_content(render_summary_md(alert))  # plain-text fallback
    msg.add_alternative(render_email_html(alert), subtype="html")
    if attach_excel:
        buffer = io.BytesIO()
        write_excel(alert.report, buffer)
        msg.add_attachment(buffer.getvalue(), maintype="application",
                           subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           filename=f"pacing_report_{alert.as_of_date}.xlsx")
    return msg


def send_email(msg: EmailMessage, host: str, port: int, user: str, password: str) -> None:
    with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


def post_webhook(url: str, payload: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"webhook returned HTTP {resp.status}")


def deliver(alert: Alert, settings: dict, env=os.environ) -> list[str]:
    """Send to every configured channel. Returns the channels used. Raises if a configured channel fails."""
    sent = []
    if alert.flagged.empty and not settings["alert"]["send_when_nothing_flagged"]:
        log.info("Nothing flagged and send_when_nothing_flagged is false; not sending")
        return sent

    recipients = [r.strip() for r in env.get("ALERT_RECIPIENTS", "").split(",") if r.strip()]
    if env.get("SMTP_USER") and env.get("SMTP_PASSWORD") and recipients:
        mail = settings["email"]
        msg = build_email(alert, env["SMTP_USER"], recipients, mail["attach_excel"])
        send_email(msg, mail["smtp_host"], mail["smtp_port"], env["SMTP_USER"], env["SMTP_PASSWORD"])
        log.info("Email sent to %d recipient(s)", len(recipients))
        sent.append("email")
    else:
        log.info("Email not configured; skipped")

    for name, var, render in (("teams", "TEAMS_WEBHOOK_URL", render_teams_card),
                              ("slack", "SLACK_WEBHOOK_URL", render_slack_message)):
        if env.get(var):
            post_webhook(env[var], render(alert))
            log.info("%s message posted", name.title())
            sent.append(name)
        else:
            log.info("%s webhook not configured; skipped", name.title())
    return sent


def write_previews(alert: Alert, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "email.html").write_text(render_email_html(alert), encoding="utf-8")
    (out_dir / "teams_card.json").write_text(json.dumps(render_teams_card(alert), indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "slack_message.json").write_text(json.dumps(render_slack_message(alert), indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_summary_md(alert), encoding="utf-8")
    log.info("Previews written to %s", out_dir)


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> list[str]:
    parser = argparse.ArgumentParser(description="Build (and optionally send) the daily pacing alert.")
    parser.add_argument("--send", action="store_true", help="send to configured channels (default: dry run)")
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR, help="folder for the preview files")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = load_settings()
    data_dir, as_of, live = config.active_dataset()
    campaigns, delivery = load_data(data_dir)
    report = compute_pacing(campaigns, delivery, as_of)
    alert = add_summary(build_alert(report, settings, as_of), settings)
    log.info("Data: %s", "simulated live data (live/)" if live else "fixed reference data (data/)")
    log.info("%s (summary: %s)", alert.subject, alert.summary_source)

    write_previews(alert, args.out)
    if summary_path := os.environ.get("GITHUB_STEP_SUMMARY"):  # shows on the GitHub Actions run page
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(render_summary_md(alert))

    if not args.send:
        log.info("Dry run: nothing sent. Use --send to deliver to configured channels.")
        return []
    return deliver(alert, settings)


if __name__ == "__main__":
    main()
