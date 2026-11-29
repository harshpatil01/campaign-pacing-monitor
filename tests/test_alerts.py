"""Tests for the pacing alert. No network: email, webhooks and the AI are faked."""

import json
from types import SimpleNamespace

import pytest

from pacing import alerts, config
from pacing.pacing import compute_pacing, load_data


@pytest.fixture
def settings():
    return alerts.load_settings()


@pytest.fixture
def alert(settings):
    campaigns, delivery = load_data()
    return alerts.build_alert(compute_pacing(campaigns, delivery, config.AS_OF), settings)


def test_flags_the_expected_campaigns(alert):
    assert list(alert.flagged["campaign_id"]) == ["C005", "C012", "C006", "C008", "C004", "C007"]
    assert alert.subject == "Pacing alert 20 Nov 2026: 5 at risk, 1 overpacing"


def test_template_summary_covers_every_flagged_campaign(alert):
    lines = alerts.template_summary(alert)
    assert len(lines) == len(alert.flagged)
    for line, cid in zip(lines, alert.flagged["campaign_id"]):
        assert line.startswith(cid)
    # and it passes the same checks the AI text has to pass (no invented numbers)
    assert alerts.validate_ai_summary(lines, alert, max_bullets=10) == []


def test_validator_rejects_invented_numbers_and_campaigns(alert):
    assert alerts.validate_ai_summary(["C005 will finish at 61.0% of booked."], alert, 5)
    assert alerts.validate_ai_summary(["C001 needs attention."], alert, 5)  # C001 is on track
    assert alerts.validate_ai_summary(["Everything looks fine."], alert, 5)  # no campaign ID
    assert alerts.validate_ai_summary([], alert, 5)
    assert alerts.validate_ai_summary(["C005 at 52.5% projected: plan a make-good."], alert, 5) == []


def test_no_api_key_uses_template(alert, settings, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    alerts.add_summary(alert, settings)
    assert alert.summary_source == "template"


def fake_anthropic(monkeypatch, text=None, error=None, stop_reason="end_turn"):
    """Replace the anthropic client with one that returns `text` or raises `error`."""

    class Messages:
        def create(self, **kwargs):
            if error:
                raise error
            return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])

    class Client:
        def __init__(self, **kwargs):
            self.messages = Messages()

    import anthropic

    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


def test_valid_ai_summary_is_used(alert, settings, monkeypatch):
    fake_anthropic(monkeypatch, text="- C005 stalled: projected 52.5% of booked, raise delivery today.\n"
                                     "- C007 is pacing 137.4%, cap daily delivery.")
    alerts.add_summary(alert, settings)
    assert alert.summary_source == "ai"
    assert alert.summary[0].startswith("C005")


@pytest.mark.parametrize("kwargs", [
    {"text": "- C005 will finish at 40.0% of booked."},     # number not in the report
    {"text": "- C005 behind.", "stop_reason": "refusal"},     # model declined
    {"error": RuntimeError("network down")},                 # API failure
])
def test_bad_or_failed_ai_falls_back_to_template(alert, settings, monkeypatch, kwargs):
    fake_anthropic(monkeypatch, **kwargs)
    alerts.add_summary(alert, settings)
    assert alert.summary_source == "template"
    assert len(alert.summary) == len(alert.flagged)


def test_email_and_cards_render(alert, settings):
    alert.summary = alerts.template_summary(alert)
    page = alerts.render_email_html(alert)
    for cid in alert.flagged["campaign_id"]:
        assert cid in page
    assert "synthetic data" in page

    teams = alerts.render_teams_card(alert)
    card = teams["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard" and len(card["body"][2]["facts"]) == 6
    assert alerts.render_slack_message(alert)["text"] == alert.subject
    json.dumps(teams), json.dumps(alerts.render_slack_message(alert))  # serialisable


def test_email_message_has_html_and_excel(alert):
    alert.summary = alerts.template_summary(alert)
    msg = alerts.build_email(alert, "ops@example.com", ["team@example.com"], attach_excel=True)
    attachments = list(msg.iter_attachments())
    assert msg["Subject"] == alert.subject
    assert attachments[0].get_filename().endswith(".xlsx")


def test_dry_run_sends_nothing(tmp_path, monkeypatch):
    for var in ("SMTP_USER", "SMTP_PASSWORD", "ALERT_RECIPIENTS", "TEAMS_WEBHOOK_URL", "SLACK_WEBHOOK_URL",
                "ANTHROPIC_API_KEY", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(alerts, "send_email", lambda *a, **k: pytest.fail("email sent in dry run"))
    monkeypatch.setattr(alerts, "post_webhook", lambda *a, **k: pytest.fail("webhook called in dry run"))

    assert alerts.main(["--out", str(tmp_path)]) == []
    assert {p.name for p in tmp_path.iterdir()} == {"email.html", "teams_card.json", "slack_message.json", "summary.md"}


def test_send_uses_only_configured_channels(alert, settings, monkeypatch):
    alert.summary = alerts.template_summary(alert)
    calls = []
    monkeypatch.setattr(alerts, "send_email", lambda msg, *a: calls.append(("email", msg["To"])))
    monkeypatch.setattr(alerts, "post_webhook", lambda url, payload: calls.append(("webhook", url)))

    env = {"SMTP_USER": "ops@example.com", "SMTP_PASSWORD": "x", "ALERT_RECIPIENTS": "a@example.com, b@example.com",
           "TEAMS_WEBHOOK_URL": "https://example.com/teams"}
    assert alerts.deliver(alert, settings, env) == ["email", "teams"]
    assert calls == [("email", "a@example.com, b@example.com"), ("webhook", "https://example.com/teams")]

    assert alerts.deliver(alert, settings, {}) == []  # nothing configured, nothing sent
